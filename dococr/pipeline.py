from pathlib import Path
from .layout import optical_table
from .readers import read
from .schedule import PROGRAM, parse_schedule

MODES = ("document","schedule")
ENGINES = ("auto","windows","paddle","paddle-vl","tesseract","vision")


def process(path, mode="document", engine="auto", language="ru", force_ocr=False, *, source_filename=None):
    if mode not in MODES or engine not in ENGINES:
        raise ValueError("Неизвестный режим или OCR-движок.")
    parts = read(path,engine,language,force_ocr,structured=mode=="schedule")
    meta = dict(schema_version="1.0", file=Path(path).name, mode=mode)
    if mode == "schedule":
        for p in parts:
            if p["lines"] and not p["tables"]:
                p["tables"] = optical_table(p["lines"])
        name = source_filename or Path(path).stem
        code = PROGRAM.search(name)
        data = parse_schedule(parts,source_program=code[1] if code else None,source_filename=name)
        if not data["lessons"] and not data["review"]:
            data["review"].append(dict(source="document",raw="",issues=["Документ не содержит распознанных занятий."]))
        return {**meta, **data}
    return {**meta, "sections": parts}
