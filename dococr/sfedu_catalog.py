"""Read the public SFedU full-time schedule selection and its download lists."""
import re
from pathlib import PurePosixPath
from urllib.parse import parse_qs, quote, unquote, urldefrag, urljoin, urlsplit

from lxml import html

CATALOG = "https://sfedu.ru/s7/schedule"
SECTIONS = re.compile(r"^(?:(?:осенний|весенний) семестр|сессионное расписание|(?:зимняя|летняя) сессия)\s*:?$", re.I)
INSTITUTES = {"ИКТИБ","ИРТСУ","ИУЭС","ИНЭП"}
LEVELS = {"bachelor":r"бакалавр\w*|бак\.?", "master":r"магистр\w*|маг(?:истратур\w*)?\.?",
          "specialist":r"специалитет\w*|спец\.?", "postgraduate":r"аспиран\w*|асп\.?",
          "residency":r"ординат\w*", "vocational":r"спо", "base_higher":r"базовое высшее образование|бво"}


def compact(text):
    return " ".join(text.split())


def departments(tree):
    selects = tree.xpath("//select")
    select = next((s for s in selects if "esesid" in (s.get("name","")+s.get("id","")).lower()
                   or "выберите подразделение" in compact(s.text_content()).lower()), None)
    if select is None:
        raise ValueError("На странице ЮФУ не найден список подразделений.")
    result = {o.get("value"):compact(o.text_content()) for o in select.xpath(".//option[@value]")
              if re.fullmatch(r"[1-9]\d*",o.get("value")) and "disabled" not in o.attrib}
    if not result:
        raise ValueError("Список подразделений пуст.")
    return result


def parse_html(payload, charset=None):
    for encoding in dict.fromkeys([charset,"utf-8-sig","cp1251"]):
        if encoding:
            try:
                return html.fromstring(payload.decode(encoding))
            except (UnicodeError, LookupError):
                pass
    return html.fromstring(payload)


def course_info(text):
    text = compact(text.lower().replace("_"," "))
    levels = [k for k,v in LEVELS.items() if re.search(r"(?<![а-яёa-z])(?:"+v+r")(?![а-яёa-z])",text)]
    years = set()
    for m in re.finditer(r"(?<!\d)([1-9])(?:\s*[-–—]\s*([1-9]))?\s*[- ]?(?:й\s*)?к(?:урс\w*|(?![а-яё]))",text):
        first, last = int(m[1]), int(m[2] or m[1])
        years.update(range(first,last+1))
    for m in re.finditer(r"\b(?:курс|маг\.?|бак\.?|асп\.?)\s*([1-9])(?!\d)",text):
        years.add(int(m[1]))
    for m in re.finditer(r"(?<!\d)((?:[1-9]\s*[,/]\s*)+[1-9])\s*курс",text):
        years.update(map(int,re.findall(r"\d",m[1])))
    for m in re.finditer(r"\b([1-9])\s+год[а-я]*\s+обучения",text):
        years.add(int(m[1]))
    return sorted(years), levels


def row_prefix(a):
    # The portal places the course label before the anchor, often after a <br>.
    pieces = []
    node = a
    while node.getparent() is not None:
        previous = node.getprevious()
        if previous is not None:
            pieces.insert(0,previous.tail or "")
            if previous.tag not in ("br","a","li","tr","div","p","h2","h3","h4"):
                pieces.insert(0,previous.text_content())
            break
        parent = node.getparent()
        pieces.insert(0,parent.text or "")
        if parent.tag in ("li","tr","p","div","body"):
            break
        node = parent
    return compact(" ".join(pieces)).strip(" -–—:")


def suffix(value):
    return PurePosixPath(unquote(urlsplit(value).path)).suffix.lower()


def file_links(tree, page_url):
    expected = parse_qs(urlsplit(page_url).query)
    for selector in tree.xpath("//select"):
        key = (selector.get("name") or selector.get("id") or "").lower()
        parameter = {"esesid":"esEsId","tftfid":"tfTfId"}.get(key)
        selected = selector.xpath(".//option[@selected]/@value")
        if parameter in expected and selected and selected[0] != expected[parameter][0]:
            raise ValueError("Сайт вернул страницу с другим выбранным подразделением или формой обучения.")
    for noise in tree.xpath("//script|//style|//nav|//footer|//header"):
        noise.drop_tree()
    section = None
    found_section = False
    links = []
    seen = set()
    external = []
    external_area = False
    level_heading = []
    for el in tree.iter():
        if not isinstance(el.tag,str):
            continue
        direct = compact(el.text or "")
        previous_text = compact(el.getprevious().tail or "") if el.getprevious() is not None else ""
        if direct.lower().startswith("расписания институтов") or previous_text.lower().startswith("расписания институтов"):
            section, external_area = None, True
        if el.tag in ("h1","h2","h3","h4","h5","b","strong","p","div","span","td"):
            heading = direct or (compact(el.text_content()) if el.tag.startswith("h") else "")
            if SECTIONS.fullmatch(heading):
                section, found_section, external_area = heading.rstrip(":"), True, False
                level_heading = []
            elif section and any(re.fullmatch(v,heading,re.I) for v in LEVELS.values()):
                level_heading = course_info(heading)[1]
            elif el.tag in ("h1","h2","h3","h4","h5") and heading:
                section = None
        if el.tag != "a":
            continue
        href = (el.get("href") or "").strip()
        if not href or href.startswith("#"):
            continue
        url = urldefrag(urljoin(page_url,href))[0]
        if urlsplit(url).scheme not in ("https","http"):
            continue
        title = compact(el.text_content()) or el.get("download") or el.get("title") or ""
        if title.upper() in INSTITUTES:
            if dict(name=title,url=url) not in external:
                external.append(dict(name=title,url=url))
            continue
        if external_area:
            continue
        if not section:
            continue
        label = row_prefix(el)
        courses,levels = course_info(label+" "+title)
        levels = levels or level_heading
        key = (url,section,label,title)
        if key not in seen:
            seen.add(key)
            links.append(dict(url=url,title=title,label=label,section=section,courses=courses,levels=levels))
    if not links:
        body = compact(tree.text_content()).lower()
        if not re.search(r"файлы[^.]{0,55}не найдены|нет (?:файлов|расписания)",body):
            raise ValueError("Нет ссылок или сообщения об отсутствии файлов. Проверьте разметку страницы.")
        if not found_section and "файлы не найдены" not in body:
            raise ValueError("Не удалось определить разделы расписания.")
    return links,external


def wire_url(url):
    return quote(url, safe=":/?#[]@!$&'()*+,;=%")
