"""Collect and convert the documents published in the SFedU full-time catalog."""
import argparse
import hashlib
import json
import os
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache, partial
from io import BytesIO
from itertools import count
from pathlib import Path, PureWindowsPath
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

from .pipeline import ENGINES, process
from .readers import EXTENSIONS, MAX_BYTES
from .sfedu_catalog import CATALOG, course_info, departments, file_links, parse_html, suffix, wire_url
from .timetable import add_day_view, course_group

ARCHIVE_EXTENSIONS = {".zip",".rar",".7z"}


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(content)
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def write_json(path, data):
    atomic(path, (json.dumps(data, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))


@lru_cache(maxsize=1)
def catalog_tls():
    if os.name!="nt":
        return ssl.create_default_context()
    try:
        import truststore
    except ImportError:
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def fetch(url, limit):
    req = Request(wire_url(url), headers={"User-Agent": "SFedU-Schedule-Parser/1.0"})
    for attempt in range(3):
        try:
            with urlopen(req,timeout=40,context=catalog_tls()) as response:
                data = response.read(limit+1)
                if not data or len(data) > limit:
                    raise ValueError("Пустой ответ или превышен допустимый размер файла.")
                return data, response.headers
        except (TimeoutError, URLError) as exc:
            if (attempt==2 or isinstance(exc,HTTPError) and exc.code not in (408,429,500,502,503,504)
                    or isinstance(getattr(exc,"reason",None),ssl.SSLCertVerificationError)):
                raise
            time.sleep(2**attempt)


def page(url):
    body, headers = fetch(url, 5*1024**2)
    return parse_html(body, headers.get_content_charset())


def catalog_page(url, snapshot, name):
    if not snapshot:
        return page(url)
    return parse_html((snapshot/name).read_bytes())



def store_file(root, body, ext):
    digest = hashlib.sha256(body).hexdigest()
    path = root/"originals"/(digest+ext)
    if not path.exists():
        atomic(path, body)
    return path


def download(root, link):
    body, headers = fetch(link["url"], MAX_BYTES)
    if headers.get_content_type()=="text/html" and not body.startswith(b"%PDF-") or (
            body.removeprefix(b"\xef\xbb\xbf").lstrip()[:32].lower().startswith((b"<!doctype html",b"<html"))):
        raise ValueError("По ссылке на документ сервер вернул HTML.")
    filename = headers.get_filename()
    if filename:
        try:
            filename = filename.encode("latin-1").decode("utf-8")
        except UnicodeError:
            pass
        link["download_name"] = Path(filename.replace("\\","/")).name
    exts = [suffix(x) for x in (filename, link["title"], link["url"]) if x]
    ext = next((x for x in exts if x in EXTENSIONS or x in ARCHIVE_EXTENSIONS), None)
    if body[:5] == b"%PDF-":
        ext = ".pdf"
    elif body.startswith(b"Rar!\x1a\x07"):
        ext = ".rar"
    elif body.startswith(b"7z\xbc\xaf\x27\x1c"):
        ext = ".7z"
    elif zipfile.is_zipfile(BytesIO(body)):
        with zipfile.ZipFile(BytesIO(body)) as z:
            names = z.namelist()
            if "word/document.xml" in names:
                ext = ".docx"
            elif "xl/workbook.xml" in names:
                ext = ".xlsm" if "xl/vbaProject.bin" in names else ".xlsx"
            elif ext not in (".ods",".odt"):
                ext = ".zip"
    if not ext:
        ext = next((x for x in exts if re.fullmatch(r"\.[a-z0-9]{1,6}",x)), ".bin")
    return store_file(root, body, ext)


def download_source(root, link):
    source = dict(link)
    path = download(root,source)
    return path,source.get("download_name")


ARCHIVE_MARKER = ".sfedu-archive.sha256"


def extraction_folder(archive, filename):
    stem = Path(filename.replace("\\","/").rsplit("/",1)[-1]).stem
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]',"_",stem).strip(" .")[:120].rstrip(" .")
    if not stem or PureWindowsPath(stem).is_reserved():
        stem = "archive"
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream,"sha256").hexdigest()
    for i in count():
        label = stem if i==0 else f"{stem}-{digest[:12]}" if i==1 else f"{stem}-{digest[:12]}-{i}"
        folder = archive.parent/label
        marker = folder/ARCHIVE_MARKER
        try:
            folder.mkdir()
        except FileExistsError:
            if (folder.resolve()==folder and marker.is_file() and marker.resolve()==marker
                    and marker.stat().st_size==len(digest) and marker.read_bytes()==digest.encode("ascii")):
                return folder
        else:
            atomic(marker,digest.encode("ascii"))
            return folder


def archive_name(path, link):
    names = (link.get("download_name"),link["title"],unquote(urlsplit(link.get("url","")).path))
    return next((name for name in names if name and suffix(name) in ARCHIVE_EXTENSIONS),path.name)


def archive_entry(folder, name):
    parts = name.replace("\\","/").rstrip("/").split("/")
    if any(not part or part in (".","..") or part.endswith((" ",".")) or
           PureWindowsPath(part).is_reserved() or part.lower()==ARCHIVE_MARKER or
           re.search(r'[<>:"|?*\x00-\x1f]',part) for part in parts):
        raise ValueError("Небезопасный путь внутри ZIP.")
    dest = folder.joinpath(*parts)
    if dest.resolve()!=dest:
        raise ValueError("Путь внутри ZIP проходит через ссылку.")
    return dest


def zip_name(entry):
    name = entry.filename
    if entry.flag_bits & 0x800:
        return name
    try:
        raw = name.encode("cp437")
    except UnicodeError:
        return name
    try:
        return raw.decode("utf-8")
    except UnicodeError:
        choices = (raw.decode(code,errors="replace") for code in ("cp866","cp1251"))
        return max(choices,key=lambda s:sum(len(w)**2 for w in re.findall(r"[А-Яа-яЁё]+",s)) -
                   8*len(re.findall(r"[^\w\s./(),+№–—-]",s)))


def seven_zip(args):
    executable = next((p for p in (os.getenv("OCR_7ZIP"),shutil.which("7z"),shutil.which("7zz"),
                                   Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"7-Zip"/"7z.exe")
                       if p and Path(p).is_file()),None)
    if not executable:
        raise ValueError("Для распаковки RAR и 7z необходим 7-Zip.")
    r = subprocess.run([str(executable),*args],stdin=subprocess.DEVNULL,capture_output=True,timeout=90)
    if r.returncode:
        raise ValueError("7-Zip не смог прочитать архив: "+r.stderr.decode("utf8","replace").strip()[:300])
    return r.stdout


def archive_entries(path):
    if path.suffix.lower()==".zip":
        with zipfile.ZipFile(path) as z:
            for entry in z.infolist():
                yield zip_name(entry),entry.file_size,entry.is_dir(),stat.S_ISLNK(entry.external_attr>>16),partial(z.read,entry)
        return
    data = seven_zip(["l","-slt","-ba","-sccUTF-8","-p__no_password__","--",str(path)]).decode("utf8")
    for record in re.split(r"\r?\n\r?\n",data):
        fields = dict(line.split(" = ",1) for line in record.splitlines() if " = " in line)
        if not fields:
            continue
        name = fields["Path"]
        special = any(fields.get(key) not in (None,"","-") for key in
                      ("Symbolic Link","Hard Link","Copy Link","Alternate Stream","Encrypted"))
        yield name,int(fields.get("Size") or "0"),fields.get("Folder")=="+",special,partial(
            seven_zip,["x","-so","-spd","-sccUTF-8","-p__no_password__","--",str(path),name])


def archive_members(path, folder, link, depth, budget):
    for name,size,is_dir,special,read_member in archive_entries(path):
        name = name.replace("\\","/")
        basename = Path(name).name
        if name.startswith("__MACOSX/") or basename.startswith(("~$","._")) or basename.lower() in (
                "thumbs.db","desktop.ini",".ds_store"):
            continue
        budget["count"] += 1
        budget["size"] += size
        if budget["count"]>500 or budget["size"]>200*1024**2:
            raise ValueError("Превышен лимит содержимого архива.")
        ext = Path(name).suffix.lower()
        years,levels = course_info(basename)
        folder_courses,folder_levels = course_info(str(Path(name).parent))
        full_name = f"{link['member']} / {name}" if "member" in link else name
        meta = dict(link,member=full_name,courses=years or folder_courses or link["courses"],
                    levels=levels or folder_levels or link["levels"])
        try:
            file = archive_entry(folder,name)
            if special:
                raise ValueError("Ссылки и зашифрованные вложения в архиве не поддерживаются.")
            if is_dir:
                file.mkdir(parents=True,exist_ok=True)
                continue
            if size>MAX_BYTES:
                raise ValueError("Файл внутри архива превышает допустимый размер.")
            body = read_member()
            if len(body)!=size:
                raise ValueError("Размер распакованного файла отличается от указанного в архиве.")
            if file.exists():
                if file.stat().st_size!=len(body) or file.read_bytes()!=body:
                    raise ValueError("Файл в папке распаковки уже существует и отличается от вложения.")
            else:
                atomic(file,body)
            if ext in ARCHIVE_EXTENSIONS:
                if depth>=2:
                    raise ValueError("Превышена глубина вложенных архивов.")
                yield from archive_members(file,extraction_folder(file,file.name),meta,depth+1,budget)
            elif ext in EXTENSIONS:
                yield file,meta
            else:
                raise ValueError("Тип вложения не поддерживается.")
        except (OSError,RuntimeError,ValueError,zipfile.BadZipFile,subprocess.SubprocessError) as exc:
            yield None,dict(meta,error=str(exc))
    if not budget["count"]:
        raise ValueError("В архиве нет документов.")


def document_quality(data, meta):
    groups = data["groups"]
    return dict(lessons=len(data["lessons"]), review=len(data["review"]),
                groups=len(groups), groups_without_program=sum(len(g["programs"])!=1 or
                                                               not g["programs"][0]["code"] for g in groups),
                slots_unknown=sum(not e["slot_numbers"] and e.get("event_type")!="assessment" for e in data["lessons"]),
                unparsed_pages=sum("unparsed" in p["role"] for p in data["pages"]),
                course_unresolved=len(meta["courses"])!=1,
                level_unresolved=len(meta["levels"])!=1)


def write_problem_list(path, departments):
    lines = ["# Где расписание не разобрано полностью", "",
             "Курс берётся из выгрузки или подписи ЮФУ. Если курс определить не удалось, это указано в списке.", ""]
    issue_count = 0
    for department in departments:
        buckets = defaultdict(set)
        for error in department["errors"]:
            buckets[None,"каталог ЮФУ"].add(error)
        for source in department["files"]:
            represented = set()
            for document in source.get("documents",[]):
                name = document["name"]
                represented.add(name)
                issues = []
                if not document["lessons"]:
                    issues.append("занятия не распознаны")
                for key,label in (("unparsed_pages","страниц не разобрано"),("review","фрагментов для сверки"),
                                  ("slots_unknown","занятий без номера пары"),("groups_without_program","групп без кода направления")):
                    if document[key]:
                        issues.append(f"{label} — {document[key]}")
                if document["course_unresolved"]:
                    issues.append("принадлежность к курсу не подтверждена")
                if document["level_unresolved"]:
                    issues.append("уровень не указан")
                if not issues:
                    continue
                directions = ", ".join(document["programs"])
                entry = f"{name} — {'; '.join(issues)}"
                if directions:
                    entry += f". Направления — {directions}"
                for course in document["courses"] or source["courses"] or [None]:
                    buckets[course,document["format"]].add(entry)
            for error in source.get("errors",[]):
                name = error.get("name") or source["title"]
                if name in represented and error["error"]=="Не распознано ни одного занятия.":
                    continue
                for course in source["courses"] or [None]:
                    buckets[course,Path(name).suffix.lstrip(".").upper() or "формат неизвестен"].add(
                        f"{name} — {error['error']}")
        if not buckets:
            continue
        lines.extend((f"## {department['name']}",""))
        for (course,fmt),entries in sorted(buckets.items(),key=lambda item:(item[0][0] or 99,item[0][1])):
            lines.append(f"- **{f'{course} курс' if course else 'Курс не определён'} · {fmt}**")
            lines.extend(f"  - {' '.join(entry.splitlines())}" for entry in sorted(entries))
            issue_count += len(entries)
        lines.append("")
    if not issue_count:
        lines.append("Проблем при обработке не обнаружено.")
    no_files = [department["name"] for department in departments
                if not department["files"] and not department["errors"]]
    if no_files:
        lines.extend(("", "## Подразделения без файлов в основной форме", ""))
        lines.extend(f"- {name}" for name in no_files)
    atomic(path,("\n".join(lines)+"\n").encode("utf-8"))
    return issue_count


def partition_courses(data, meta):
    entries = data["lessons"]+data["review"]+data.get("declared_windows",[])
    known = defaultdict(set)
    for entry in entries:
        for g in entry.get("groups",[]):
            course = entry.get("group_courses",{}).get(g)
            level = entry.get("group_levels",{}).get(g)
            if course is not None or level is not None:
                known[g].add((level,course))
    default_course = meta["courses"][0] if len(meta["courses"])==1 else None
    default_level = meta["levels"][0] if len(meta["levels"])==1 else "unspecified"

    def key_for(entry, group):
        level = entry.get("group_levels",{}).get(group)
        course = entry.get("group_courses",{}).get(group)
        if len(known[group])==1:
            known_level,known_course = next(iter(known[group]))
            level,course = level or known_level,course or known_course
        if level is None:
            match = re.search(r"\d{2}\.(03|04|05)\.\d{2}",group)
            if match:
                level = {"03":"bachelor","04":"master","05":"specialist"}[match[1]]
        return level or default_level,course or default_course

    buckets = defaultdict(lambda:{"lessons":[],"review":[]})
    for field in ("lessons","review","declared_windows"):
        for entry in data.get(field,[]):
            targets = defaultdict(list)
            for group in entry.get("groups",[]):
                targets[key_for(entry,group)].append(group)
            if not targets:
                targets[(default_level,default_course)] = []
            for key,groups in targets.items():
                value = dict(entry,groups=groups)
                for label in ("group_courses","group_levels","program_labels"):
                    if label in value:
                        value[label] = {g:v for g,v in value[label].items() if g in groups}
                buckets[key]["lessons" if field=="declared_windows" else field].append(value)

    for key,records in buckets.items():
        groups = {g for e in records["lessons"]+records["review"] for g in e["groups"] if not course_group(g)}
        result = dict(data,**records,groups=[g for g in data["groups"] if g["group"] in groups])
        yield key,add_day_view(result)


def convert_department(root, links, info, run, folder, downloads, engine, force, pending):
    buckets = defaultdict(list)
    sources = {}
    for link in links:
        record = dict(link)
        info["files"].append(record)
        try:
            if "path" in link:
                path = Path(link["path"])
            else:
                if link["url"] not in downloads:
                    downloads[link["url"]] = pending[link["url"]].result()
                path,filename = downloads[link["url"]]
                if filename:
                    record["download_name"] = link["download_name"] = filename
                    courses,levels = course_info(filename)
                    link.update(courses=link["courses"] or courses,levels=link["levels"] or levels)
                record["original"] = path.relative_to(root).as_posix()
            if path.suffix.lower() in ARCHIVE_EXTENSIONS:
                target = extraction_folder(path,archive_name(path,link))
                record["extracted"] = target.relative_to(root).as_posix() if target.is_relative_to(root) else str(target)
                documents = archive_members(path,target,link,0,{"count":0,"size":0})
            else:
                documents = [(path,link)]
            for document,meta in documents:
                try:
                    if document is None:
                        raise ValueError(meta["error"])
                    with document.open("rb") as stream:
                        digest = hashlib.file_digest(stream,"sha256").hexdigest()
                    if digest not in sources:
                        sources[digest] = (document,[])
                    sources[digest][1].append((record,meta))
                except Exception as exc:
                    record.setdefault("errors",[]).append(dict(name=meta.get("member") or meta["title"],error=str(exc)))
        except Exception as exc:
            record.setdefault("errors",[]).append(dict(error=str(exc)))
    for digest,(document,published) in sources.items():
        record,first = published[0]
        meta = dict(first,sha256=digest,publications=[link for _,link in published])
        for other,link in published[1:]:
            other.setdefault("duplicates",[]).append(dict(name=link.get("member") or link["title"],sha256=digest))
        try:
            label = document.name if meta.get("member") else meta.get("download_name") or meta["title"]
            data = process(document,"schedule",engine,"ru",force,source_filename=label)
            data["file"] = meta.get("member") or meta.get("download_name") or meta["title"]
            years,levels = course_info(" | ".join(data["timetable_headings"]))
            meta["courses"] = sorted({x for _,link in published for x in link["courses"]}) or years
            meta["levels"] = sorted({x for _,link in published for x in link["levels"]}) or levels
            extension = document.suffix.lstrip(".").upper()
            methods = {p["method"] for p in data["pages"] if p["role"] and
                       any(role in p["role"] for role in ("schedule","unparsed","curriculum"))}
            if extension=="PDF":
                extension += " (смешанный)" if "native" in methods and len(methods)>1 else (
                    " (скан)" if methods and "native" not in methods else " (текстовый)")
            if meta.get("member"):
                extension += f" в {Path(meta['title']).suffix.lstrip('.').upper()}"
            for (level,year),schedule in partition_courses(data,meta):
                source = dict(meta,courses=[year] if year else [],levels=[level] if level!="unspecified" else [])
                quality = document_quality(schedule,source)
                programs = {p["code"] or p["name"] for g in schedule["groups"] for p in g["programs"]}
                programs.update(label for entry in schedule["lessons"] for label in entry.get("program_labels",{}).values())
                record.setdefault("documents",[]).append(dict(name=data["file"],courses=source["courses"],
                                                              levels=source["levels"],sha256=digest,format=extension,
                                                              programs=sorted(p for p in programs if p),**quality))
                buckets[year].append(dict(level=level,source=source,schedule=schedule))
            if not data["lessons"]:
                record.setdefault("errors",[]).append(dict(name=data["file"],error="Не распознано ни одного занятия."))
        except Exception as exc:
            record.setdefault("errors",[]).append(dict(name=meta.get("member") or meta["title"],error=str(exc)))
    for course,documents in sorted(buckets.items(),key=lambda item:item[0] or 99):
        dest = run/"courses"/folder/f"course-{course or 'unknown'}.json"
        levels = sorted({document["level"] for document in documents})
        write_json(root/dest, dict(version=2, department=dict(id=info["id"],name=info["name"]),
                                   level=levels[0] if len(levels)==1 else None,levels=levels,
                                   course=course,documents=documents))
        info["exports"].append(dest.as_posix())


def local_link(path):
    years,levels = course_info(path.name)
    item = dict(path=str(path.resolve()),title=path.name,courses=years,levels=levels,section=None)
    if os.name == "nt":
        try:
            origin = Path(str(path)+":Zone.Identifier").read_text(encoding="utf-8",errors="replace")
        except OSError:
            return item
        for line in origin.splitlines():
            key,_,url = line.partition("=")
            if key in ("HostUrl","ReferrerUrl") and urlsplit(url).scheme == "https" and urlsplit(url).hostname == "sfedu.ru":
                item["url" if key == "HostUrl" else "referrer"] = url
    return item


def build(root, *, local=None, department_name=None, engine="auto", force=False, snapshot=None, reuse_downloads=False):
    if engine=="vision":
        raise ValueError("Для массового импорта ЮФУ доступны только локальные OCR-движки.")
    root = root.resolve()
    stamp = datetime.now(timezone.utc)
    run = Path("runs")/(stamp.strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:8])
    manifest = dict(version=1,created_at=stamp.isoformat(),scope="local" if local else "full_time_catalog",
                    catalog_url=None if local else CATALOG, departments=[],external_sites=[])
    downloads = {}
    cached = {}
    if reuse_downloads:
        previous = json.loads((root/"index.json").read_text(encoding="utf-8"))
        if previous["scope"]!="full_time_catalog":
            raise ValueError("Для повторного разбора нужен индекс очного каталога ЮФУ.")
        cached = {item["id"]:item for item in previous["departments"]}
        manifest["catalog_fetched_at"] = previous.get("catalog_fetched_at",previous["created_at"])
        manifest["external_sites"] = previous.get("external_sites",[])
        directory = {code:item["name"] for code,item in cached.items()}
        originals = (root/"originals").resolve()
        for item in cached.values():
            for source in item["files"]:
                if source.get("original"):
                    path = (root/source["original"]).resolve()
                    if path.is_relative_to(originals) and path.is_file():
                        downloads[source["url"]] = path,source.get("download_name")
    else:
        directory = {"local":department_name} if local else departments(catalog_page(CATALOG,snapshot,"index.html"))
        if not local:
            manifest["catalog_fetched_at"] = stamp.isoformat()
    for code,name in directory.items():
        print(f"[{code}] {name}",flush=True)
        info = dict(id=code if not local else None,name=name,files=[],exports=[],errors=[])
        manifest["departments"].append(info)
        if local:
            links = [local_link(p) for p in local]
            refs = {parse_qs(urlsplit(link.get("referrer","")).query).get("x",[""])[0] for link in links}
            if len(refs) == 1:
                match = re.fullmatch(r"ELS/(\d+)",refs.pop())
                if match:
                    info["id"] = code = match[1]
        elif code in cached:
            previous_department = cached[code]
            info["page_url"] = previous_department.get("page_url",CATALOG)
            info["errors"].extend(previous_department["errors"])
            links = [{key:source[key] for key in ("url","title","label","section","courses","levels")}
                     for source in previous_department["files"]]
        else:
            url = CATALOG+"?"+urlencode({"esEsId":code,"tfTfId":"1"})
            info["page_url"] = url
            try:
                links,external = file_links(catalog_page(url,snapshot,f"{code}.html"),url)
                for item in external:
                    if item not in manifest["external_sites"]:
                        manifest["external_sites"].append(item)
            except Exception as exc:
                info["errors"].append(str(exc))
                continue
        with ThreadPoolExecutor(max_workers=4) as pool:
            pending = {}
            for link in links:
                if "path" in link:
                    continue
                download_url = link["url"]
                if reuse_downloads and download_url not in downloads:
                    missing = dict(link,errors=[dict(error="Оригинал отсутствует среди скачанных файлов.")])
                    info["files"].append(missing)
                elif download_url not in downloads and download_url not in pending:
                    pending[download_url] = pool.submit(download_source,root,link)
            if reuse_downloads:
                links = [link for link in links if link["url"] in downloads]
            convert_department(root,links,info,run,code,downloads,engine,force,pending)
    manifest["complete"] = not any(d["errors"] or any(f.get("errors") for f in d["files"]) for d in manifest["departments"])
    manifest["file_count"] = sum(len(d["files"]) for d in manifest["departments"])
    documents = [doc for d in manifest["departments"] for f in d["files"] for doc in f.get("documents",[])]
    keys = ("lessons","review","slots_unknown","groups_without_program","unparsed_pages","course_unresolved","level_unresolved")
    manifest["quality"] = {k:sum(doc[k] for doc in documents) for k in keys}
    per_file = defaultdict(int)
    for doc in documents:
        per_file[doc["sha256"]] = max(per_file[doc["sha256"]],doc["unparsed_pages"])
    manifest["quality"]["unparsed_pages"] = sum(per_file.values())
    manifest["quality"]["documents"] = len(per_file)
    manifest["problem_list"] = "problems.md"
    manifest["run_problem_list"] = (run/"problems.md").as_posix()
    manifest["courses_dir"] = (run/"courses").as_posix()
    manifest["quality"]["problem_list_items"] = write_problem_list(root/run/"problems.md",manifest["departments"])
    manifest["publication_ready"] = (not local and manifest["complete"] and bool(documents)
                                     and not any(doc[k] for doc in documents for k in keys if k!="lessons"))
    write_json(root/run/"index.json",manifest)
    atomic(root/"problems.md",(root/run/"problems.md").read_bytes())
    write_json(root/"index.json",manifest)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Очные расписания всех подразделений ЮФУ")
    parser.add_argument("--output",type=Path,default=Path("results/sfedu"))
    parser.add_argument("--engine",choices=[engine for engine in ENGINES if engine!="vision"],default="auto")
    parser.add_argument("--force-ocr",action="store_true")
    parser.add_argument("--require-ready",action="store_true",help="Код 3, если выборка не прошла проверки для публикации.")
    parser.add_argument("--local",nargs="+",type=Path,metavar="FILE",help="Обработать локальные оригиналы")
    parser.add_argument("--department-name",help="Название подразделения для --local")
    parser.add_argument("--catalog-html",type=Path,help="Копии index.html и <код>.html. Файлы расписаний скачиваются по ссылкам.")
    parser.add_argument("--reuse-downloads",action="store_true",help="Повторно разобрать файлы из последнего индекса без сети.")
    args = parser.parse_args(argv)
    if bool(args.local) != bool(args.department_name):
        parser.error("Для локальных файлов укажите --local и --department-name вместе.")
    if args.local and args.catalog_html:
        parser.error("--local и --catalog-html используются в разных режимах.")
    if args.reuse_downloads and (args.local or args.catalog_html):
        parser.error("--reuse-downloads используется отдельно от --local и --catalog-html.")
    try:
        report = build(args.output,local=args.local,department_name=args.department_name,
                       engine=args.engine,force=args.force_ocr,snapshot=args.catalog_html,reuse_downloads=args.reuse_downloads)
    except Exception as exc:
        parser.exit(1,f"Не удалось собрать каталог: {exc}\n")
    print(f"Подразделений: {len(report['departments'])}. Файлов в каталоге: {report['file_count']}. "
          f"Индекс: {args.output.resolve()/'index.json'}")
    if not report["complete"]:
        return 2
    if args.require_ready and not report["publication_ready"]:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
