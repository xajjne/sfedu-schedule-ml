"""Explicit opt-in vision transcription with the project's OCR prompt."""
import base64
import io
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent


def record(props):
    return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}


def array(items):
    return {"type":"array","items":items}


string = {"type":"string"}
integer = {"type":"integer","minimum":1}
CELL = record(dict(row=integer,col=integer,rowspan=integer,colspan=integer,text=string))
SCHEMA = record(dict(text=string,tables=array(record(dict(title=string,cells=array(CELL)))),warnings=array(string)))


def read_image(image, label):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise ValueError("Для --engine vision задайте OPENAI_API_KEY.")
    thumb = ImageOps.exif_transpose(image).convert("RGB")
    thumb.thumbnail((3500,3500),Image.Resampling.LANCZOS)
    stream = io.BytesIO()
    thumb.save(stream,format="PNG")
    url = "data:image/png;base64,"+base64.b64encode(stream.getvalue()).decode("ascii")
    body = {"model":os.getenv("OCR_VISION_MODEL","gpt-5.4-mini"),"store":False,
            "instructions":(ROOT/"prompts"/"ocr_ru.md").read_text(encoding="utf-8"),
            "input":[{"role":"user","content":[{"type":"input_text","text":"Транскрибируй приложенную страницу."},
                                               {"type":"input_image","image_url":url,"detail":"high"}]}],
            "text":{"format":{"type":"json_schema","name":"transcription","schema":SCHEMA,"strict":True}}}
    request = Request("https://api.openai.com/v1/responses", data=json.dumps(body).encode(),
                      headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    try:
        with urlopen(request,timeout=180) as response:
            payload = json.load(response)
    except HTTPError as exc:
        raise ValueError(f"Vision API вернул HTTP {exc.code}. Проверьте доступ к модели и лимит.") from exc
    if payload.get("status") != "completed":
        raise ValueError("Модель не завершила чтение страницы. Результат не принят.")
    text = "".join(c["text"] for item in payload.get("output",[]) for c in item.get("content",[])
                   if c["type"] == "output_text")
    if not text:
        raise ValueError("Модель не вернула транскрипцию.")
    part = json.loads(text)
    for table in part["tables"]:
        if any(max(c["row"], c["rowspan"])>100000 or max(c["col"],c["colspan"])>16000 for c in table["cells"]):
            raise ValueError("Модель вернула недопустимые координаты таблицы.")
    part.update(location=label,method="vision",lines=[])
    return part

