import bisect
import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, time
from pathlib import Path
from statistics import median

import pdfplumber
import pypdfium2 as pdfium
from docx import Document
from docx.table import Table
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from PIL import Image, ImageFilter, ImageOps, ImageSequence

from .engines import recognize
from .schedule import weekday
from .table_grid import adaptive_grid, align_scan, assemble_tables, clean_grid, grid_area, grid_bounds, raster_grid, tokens_from

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".webp", ".bmp"}
OFFICE_CONVERSION = {".doc": "docx", ".odt": "docx", ".xls": "xlsx", ".ods": "xlsx"}
EXTENSIONS = {".pdf", ".docx", ".xlsx", ".xlsm"} | IMAGE_EXTENSIONS | OFFICE_CONVERSION.keys()
MAX_BYTES = 50 * 1024 * 1024
MAX_PAGES = 300


def cell(r, c, value, rs=1, cs=1):
    return dict(row=r, col=c, rowspan=rs, colspan=cs, text=value)


def section(label, text="", method="native"):
    return dict(location=label, text=text, method=method, tables=[], warnings=[], lines=[])


def recognize_table_regions(image, grids, lines, engine, language):
    words = tokens_from(lines)
    for grid in grids:
        x0,y0,x1,y1 = map(round,grid_bounds(grid))
        bounds = (max(0,x0-12),max(0,y0-12),min(image.width,x1+12),min(image.height,y1+12))
        crop = image.crop(bounds).convert("L")
        scale = min(1.9,3900/max(crop.size))
        if scale <= 1.10:
            continue
        enhanced = ImageOps.autocontrast(crop,cutoff=1).filter(ImageFilter.UnsharpMask(1,110,2))
        enhanced = enhanced.resize(tuple(round(v*scale) for v in enhanced.size),Image.Resampling.LANCZOS)
        scaled,_ = recognize(enhanced,engine,language,True)
        sx,sy = enhanced.width/crop.width,enhanced.height/crop.height
        x,y = bounds[:2]
        recovered = [dict(w,box=[value/(sx if i%2==0 else sy)+(x if i%2==0 else y)
                                  for i,value in enumerate(w["box"])]) for w in tokens_from(scaled)]
        def interior(word):
            a,b,c,d = word["box"]
            return x0<=(a+c)/2<=x1 and y0<=(b+d)/2<=y1
        inside = [w for w in recovered if interior(w)]
        if len(inside)>=len([w for w in words if interior(w)]):
            words = [w for w in words if not interior(w)]+inside
    return [dict(text="",words=words)]


def image_section(image, label, engine, language, structured=False, vector_tables=(), page_size=None):
    if image.width * image.height > 65_000_000:
        raise ValueError("Изображение превышает 65 Мп.")
    if engine == "vision":
        from .vision import read_image
        return read_image(image, label)
    if engine == "paddle-vl":
        from .paddle_layout import read_image
        return read_image(image,label)
    part = section(label, method="windows" if engine == "auto" and os.name == "nt" else
                   ("paddle" if engine == "auto" else engine))
    grids = []
    adaptive = False
    if structured:
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((3950,3950),Image.Resampling.LANCZOS)
        if vector_tables:
            sx,sy = image.width/page_size[0],image.height/page_size[1]
            grids = [[(a*sx,b*sy,c*sx,d*sy) for a,b,c,d in t.cells] for t in vector_tables]
        if not grids:
            grids = raster_grid(image) or raster_grid(image,faint=True)
            alternative = adaptive_grid(image)
            if alternative:
                main = max(alternative,key=grid_area)
                existing = max(grids,key=grid_area,default=[])
                columns = len({b[0] for b in main})
                old_columns = len({b[0] for b in existing})
                if (grid_area(main)>max(map(grid_area,grids),default=0)*1.18 or
                        columns+2<old_columns and grid_area(main)>grid_area(existing)*.75):
                    grids,adaptive = alternative,True
        if not grids:
            aligned = align_scan(image)
            if aligned is not image:
                grids = raster_grid(aligned) or raster_grid(aligned,faint=True)
                if grids:
                    image = aligned
    ocr_input = clean_grid(image,grids) if grids and not adaptive else image
    part["lines"], part["warnings"] = recognize(ocr_input, engine, language, bool(grids))
    part["text"] = "\n".join(x["text"] for x in part["lines"])
    if not part["lines"] and sum(ocr_input.convert("L").histogram()[:224])<16:
        part.update(is_blank=True,warnings=[])
    if grids:
        table_lines = recognize_table_regions(ocr_input,grids,part["lines"],part["method"],language
                      ) if adaptive and part["method"] in ("windows","tesseract") else part["lines"]
        if adaptive and engine=="tesseract" and os.name=="nt":
            fallback,_ = recognize(image,"windows",language,True)
            sidebar = [(min(b[0] for b in g),min(b[2] for b in g)) for g in grids]
            def first_column(word):
                center = (word["box"][0]+word["box"][2])/2
                return any(a<=center<=b for a,b in sidebar)
            table_lines = [dict(text="",words=[w for w in tokens_from(table_lines) if not first_column(w)] +
                                [w for w in tokens_from(fallback) if first_column(w)])]
            part["text"] += "\n"+"\n".join(line["text"] for line in fallback)
        part["tables"] = assemble_tables(grids,table_lines,ocr_input)
        part["table_geometry"] = "pdf_vector" if vector_tables else "adaptive_grid" if adaptive else "image_grid"
    return part


def read_scanned_page(image, label, engine, language, structured, vector_tables, page_size):
    part = image_section(image,label,engine,language,structured,vector_tables,page_size)
    if not structured or part["method"] not in ("windows","paddle","tesseract") or part.get("is_blank"):
        return part

    def words(result):
        return len(re.findall(r"[^\W\d_]{4,}",result["text"]))

    if words(part)>=12:
        return part
    for angle in (Image.Transpose.ROTATE_270,Image.Transpose.ROTATE_90):
        rotated = align_scan(image.transpose(angle))
        candidate = image_section(rotated,label,engine,language,structured)
        if words(candidate)>=max(18,words(part)*3):
            candidate["source_rotation"] = 270 if angle==Image.Transpose.ROTATE_270 else 90
            return candidate
    return part


def rotated_weekdays(table, header_box):
    page = table.page
    x0,_,x1,header_bottom = header_box
    lower = table.bbox[3]
    bounds = sorted({header_bottom,lower,*[e["top"] for e in page.horizontal_edges
                     if abs(e["x0"]-x0)<1 and e["x1"]>=x1-1 and header_bottom+1<e["top"]<lower-1]})
    bounds = [b for i,b in enumerate(bounds) if i==0 or b-bounds[i-1]>1]
    for a,b in zip(bounds,bounds[1:]):
        chars = [c for c in page.chars if not c.get("upright",True) and
                 x0<=(c["x0"]+c["x1"])/2<x1 and a<=(c["top"]+c["bottom"])/2<b]
        label = weekday("".join(c["text"] for c in sorted(chars,key=lambda c:c["top"])))
        if label:
            yield (x0,a,x1,b),label


def pdf_table(table, title, small_print=False):
    xs = sorted(set(b[0] for b in table.cells) | {table.bbox[2]})
    ys = sorted(set(b[1] for b in table.cells) | {table.bbox[3]})
    cells = []
    options = {"x_tolerance":.75,"y_tolerance":.65} if small_print else {}
    contents = [(box,value) for row,values in zip(table.rows,table.extract(**options))
                for box,value in zip(row.cells,values) if value and box is not None]
    if small_print:
        head = next((box for box,value in contents if box[0]==xs[0] and
                     "".join(value.lower().split()) in ("деньнедели","день","дни")),None)
        if head and not any(box[0]==xs[0] and weekday(value) for box,value in contents):
            for (x0,a,x1,b),value in rotated_weekdays(table,head):
                close_a = min(ys,key=lambda y:abs(y-a))
                close_b = min(ys,key=lambda y:abs(y-b))
                contents.append(((x0,close_a,x1,close_b),value))
    for box,value in sorted(contents,key=lambda item:(item[0][1],item[0][0])):
        c,r = bisect.bisect_left(xs,box[0]),bisect.bisect_left(ys,box[1])
        ce,re = bisect.bisect_left(xs,box[2]-.01),bisect.bisect_left(ys,box[3]-.01)
        item = cell(r+1,c+1,value,max(1,re-r),max(1,ce-c))
        item["box"] = list(box)
        if "(cid:" in value:
            item["issues"] = ["В текстовом слое PDF есть символы без расшифровки."]
        cells.append(item)
    return {"title": title, "cells": cells}


def read_pdf(path, engine, language, force, structured=False):
    parts = []
    with pdfplumber.open(path) as doc, pdfium.PdfDocument(str(path)) as render:
        if len(doc.pages) > MAX_PAGES:
            raise ValueError("Слишком много страниц.")
        for index, page in enumerate(doc.pages):
            text = page.extract_text() or ""
            part = section(f"page:{index + 1}", text)
            has_large_image = any(im["width"] * im["height"] > .12 * page.width * page.height
                                  for im in page.images)
            font_sizes = [c["size"] for c in page.chars if c.get("upright")]
            small_print = structured and font_sizes and median(font_sizes)<5
            settings = dict(snap_tolerance=.6,join_tolerance=.6,intersection_tolerance=.6,
                            edge_min_length=1) if small_print else {}
            native_tables = sorted(page.find_tables(settings),key=lambda t:t.bbox[1])
            # Mixed pages can have a digital header and a scanned body.
            unmapped = text.count("(cid:")
            broken_encoding = unmapped and (not native_tables or unmapped*60>len(text))
            if force or has_large_image or broken_encoding or (
                    not text.strip() and (page.images or page.curves or page.rects or page.lines)):
                rp = render[index]
                scale = min(300/72, 3950/max(rp.get_size()))
                bitmap = rp.render(scale=scale)
                try:
                    optical = read_scanned_page(bitmap.to_pil(),part["location"],engine,language,structured,
                                                native_tables if force or not has_large_image else (),
                                                (page.width,page.height))
                finally:
                    bitmap.close()
                    rp.close()
                part = optical
                if text.strip():
                    part["native_text"] = text
            # A successful vision pass already covers the full page, including visible tables.
            if part["tables"] or force and structured:
                parts.append(part)
                page.close()
                continue
            previous_bottom = 0
            for table in native_tables:
                top = table.bbox[1]
                title = ""
                if top > previous_bottom + 1:
                    title = page.crop((0, previous_bottom, page.width, top)).extract_text() or ""
                native_table = pdf_table(table, title, small_print)
                if native_table["cells"]:
                    part["tables"].append(native_table)
                previous_bottom = max(previous_bottom, table.bbox[3])
            parts.append(part)
            page.close()
    return parts


def display(value):
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time() else value.isoformat()
    return str(value).strip() if value is not None else ""


def read_excel(path, engine, language, structured=False):
    book = load_workbook(path, data_only=False)
    cached = None
    parts = []
    images = {}
    try:
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                continue
            if sheet.max_column * sheet.max_row > 1_000_000:
                raise ValueError(f"Слишком большая область листа {sheet.title}.")
            part = section("sheet:" + sheet.title)
            spans = {(m.min_row, m.min_col): (m.max_row-m.min_row+1, m.max_col-m.min_col+1)
                     for m in sheet.merged_cells.ranges}
            cells = []
            for row in sheet.iter_rows():
                for x in row:
                    if x.value is None:
                        continue
                    value = x.value
                    if x.data_type == "f":
                        if cached is None:
                            cached = load_workbook(path, data_only=True)
                        value = cached[sheet.title][x.coordinate].value
                        if value is None:
                            part["warnings"].append(f"{x.coordinate}: у формулы нет сохранённого результата.")
                            continue
                    cells.append(cell(x.row, x.column, display(value), *spans.get((x.row,x.column), (1,1))))
            part["tables"].append(dict(title=sheet.title, cells=cells))
            part["text"] = "\n".join(f"{get_column_letter(c['col'])}{c['row']}\t{c['text']}" for c in cells)
            parts.append(part)
            for n, embedded in enumerate(sheet._images, 1):
                raw = embedded._data()
                digest = hashlib.sha256(raw).digest()
                location = f"{part['location']}/image:{n}"
                if digest not in images:
                    with Image.open(io.BytesIO(raw)) as img:
                        images[digest] = image_section(img,location,engine,language,structured)
                parts.append(dict(images[digest],location=location))
    finally:
        book.close()
        if cached:
            cached.close()
    return parts


def word_table(table, title):
    cells = []
    by_element = {}
    for r, row in enumerate(table.rows, 1):
        for c, obj in enumerate(row.cells, 1 + row.grid_cols_before):
            key = obj._tc
            if key not in by_element:
                entry = cell(r, c, obj.text)
                by_element[key] = entry
                if obj.text.strip():
                    cells.append(entry)
            else:
                entry = by_element[key]
                entry.update(rowspan=r-entry["row"]+1, colspan=max(entry["colspan"], c-entry["col"]+1))
    return dict(title=title, cells=cells)


def read_word(path, engine, language, structured=False):
    doc = Document(path)
    main = section("docx:body")
    parts, lines, title = [main], [], ""
    preceding = []
    for block in doc.iter_inner_content():
        if isinstance(block, Table):
            table = word_table(block, title)
            if structured:
                table["context"] = "\n".join(preceding[-12:])
            main["tables"].append(table)
            lines.extend(c["text"] for c in table["cells"])
        elif block.text.strip():
            lines.append(block.text)
            title = block.text
            preceding.append(block.text)
    main["text"] = "\n".join(lines)
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if name.startswith("word/media/") and Path(name).suffix.lower() in IMAGE_EXTENSIONS:
                with Image.open(io.BytesIO(archive.read(name))) as image:
                    parts.append(image_section(image, name, engine, language, structured))
            elif name.startswith(("word/header","word/footer","word/footnotes","word/endnotes")) and name.endswith(".xml"):
                from xml.etree import ElementTree
                root = ElementTree.fromstring(archive.read(name))
                val = "\n".join("".join(x.text or "" for x in p.findall(".//{*}t")) for p in root.findall(".//{*}p"))
                if val.strip():
                    parts.append(section(name, val))
    return parts


def office_binary():
    configured = os.environ.get("OCR_SOFFICE")
    if configured:
        return configured
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if binary or os.name!="nt":
        return binary
    for key in ("ProgramFiles","ProgramFiles(x86)"):
        if os.environ.get(key):
            candidate = Path(os.environ[key],"LibreOffice","program","soffice.com")
            if candidate.is_file():
                return str(candidate)


def read(path, engine="auto", language="ru", force=False, structured=False):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in EXTENSIONS or not path.is_file():
        raise ValueError("Нужен существующий файл поддерживаемого формата.")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("Файл превышает 50 МиБ.")
    if suffix in OFFICE_CONVERSION:
        exe = office_binary()
        if not exe:
            raise ValueError("Для DOC/XLS/ODT/ODS нужен LibreOffice. При нестандартной установке задайте OCR_SOFFICE.")
        with tempfile.TemporaryDirectory() as folder:
            dest = OFFICE_CONVERSION[suffix]
            subprocess.run([exe, "-env:UserInstallation=" + Path(folder,"profile").as_uri(), "--headless",
                            "--convert-to", dest, "--outdir", folder, str(path.resolve())], check=True, timeout=150)
            return read(Path(folder, path.stem+"."+dest), engine, language, force, structured)
    if suffix in {".docx", ".xlsx", ".xlsm"}:
        with zipfile.ZipFile(path) as z:
            if sum(x.file_size for x in z.infolist()) > 200*1024**2:
                raise ValueError("Слишком большой распакованный документ.")
        return (read_word if suffix == ".docx" else read_excel)(path, engine, language, structured)
    if suffix == ".pdf":
        return read_pdf(path, engine, language, force, structured)
    with Image.open(path) as image:
        if getattr(image, "n_frames", 1) > MAX_PAGES:
            raise ValueError("Слишком много кадров.")
        return [image_section(frame, f"page:{n}", engine, language, structured)
                for n, frame in enumerate(ImageSequence.Iterator(image), 1)]

