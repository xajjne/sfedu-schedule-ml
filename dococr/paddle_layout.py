import os
from functools import lru_cache
from pathlib import Path

from lxml import html
from PIL import ImageOps


def table_cells(markup):
    if not markup or "<table" not in markup.lower():
        return []
    root = html.fragment_fromstring(markup,create_parent="div")
    tables = []
    for table in root.xpath(".//table[not(ancestor::table)]"):
        occupied = set()
        cells = []
        for row,tr in enumerate(table.xpath("./tr|./thead/tr|./tbody/tr|./tfoot/tr"),1):
            column = 1
            for node in tr.xpath("./th|./td"):
                while (row,column) in occupied:
                    column += 1
                rowspan,colspan = (int(node.get(key,"1")) for key in ("rowspan","colspan"))
                if not 1<=rowspan<=300 or not 1<=colspan<=100 or column+colspan>150 or row>1000:
                    raise ValueError("Некорректный размер ячейки PaddleOCR.")
                region = {(r,c) for r in range(row,row+rowspan) for c in range(column,column+colspan)}
                if occupied.intersection(region):
                    raise ValueError("Пересекающиеся ячейки PaddleOCR.")
                occupied.update(region)
                for br in node.xpath(".//br"):
                    br.tail = "\n"+(br.tail or "")
                value = node.text_content().strip()
                if value:
                    cells.append(dict(row=row,col=column,rowspan=rowspan,colspan=colspan,text=value))
                column += colspan
        if cells:
            tables.append(cells)
    return tables


@lru_cache(maxsize=1)
def vl_model():
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME",str(Path(__file__).resolve().parents[1]/".ocr-tools"/"paddle"))
    try:
        from paddleocr import PaddleOCRVL
    except ImportError as exc:
        raise ValueError("Установите paddlepaddle и paddleocr[doc-parser] для режима paddle-vl.") from exc
    models = {key:os.environ[variable] for key,variable in (
        ("layout_detection_model_dir","OCR_PADDLE_LAYOUT_DIR"),
        ("vl_rec_model_dir","OCR_PADDLE_VL_DIR"),
    ) if os.getenv(variable)}
    return PaddleOCRVL(pipeline_version="v1.5",device=os.getenv("OCR_DEVICE","cpu"),
                       use_doc_orientation_classify=False,use_doc_unwarping=False,**models)


def read_image(image,label):
    import numpy as np
    frame = ImageOps.exif_transpose(image).convert("RGB")
    results = iter(vl_model().predict(np.asarray(frame)[:,:,::-1].copy()))
    result = next(results)
    raw = result.json
    result = raw.get("res",raw)
    text,tables,warnings = [],[],[]
    for block in result["parsing_res_list"]:
        content = block["block_content"]
        if block["block_label"]=="table":
            try:
                cells = table_cells(content)
                if not cells:
                    raise ValueError("PaddleOCR не вернул сетку для найденной таблицы.")
                tables.extend(dict(title="\n".join(text[-3:]),cells=part) for part in cells)
            except ValueError as exc:
                warnings.append(str(exc))
        else:
            text.append(content)
    return dict(location=label,text="\n".join(text),method="paddle-vl",tables=tables,warnings=warnings,
                lines=[],table_geometry="paddle-vl" if tables else None)
