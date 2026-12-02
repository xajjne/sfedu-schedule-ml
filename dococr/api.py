"""WSGI endpoint. The server operator chooses the OCR engine."""
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from .pipeline import MODES, process
from .readers import EXTENSIONS, MAX_BYTES


def response(start,status,data):
    body = json.dumps(data,ensure_ascii=False).encode("utf-8")
    start(status,[("Content-Type","application/json; charset=utf-8"),("Content-Length",str(len(body))),
                  ("Cache-Control","no-store")])
    return [body]


def app(env,start):
    if env["PATH_INFO"] == "/health":
        return response(start,"200 OK",{"status":"ok"})
    if env["PATH_INFO"] != "/v1/extract":
        return response(start,"404 Not Found",{"error":"Маршрут не найден."})
    if env["REQUEST_METHOD"] != "POST":
        return response(start,"405 Method Not Allowed",{"error":"Требуется POST."})
    q = parse_qs(env.get("QUERY_STRING",""))
    name = q.get("filename",[""])[0].replace("\\","/").rsplit("/",1)[-1]
    suffix = Path(name).suffix.lower()
    mode = q.get("mode",["document"])[0]
    if suffix not in EXTENSIONS or mode not in MODES:
        return response(start,"400 Bad Request",{"error":"Проверьте filename и mode."})
    try:
        length = int(env.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    if length <= 0:
        return response(start,"411 Length Required",{"error":"Нужен Content-Length > 0."})
    if length > MAX_BYTES:
        return response(start,"413 Content Too Large",{"error":"Максимум 50 МиБ."})
    try:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory,"upload"+suffix)
            with path.open("wb") as f:
                remain = length
                while remain:
                    chunk = env["wsgi.input"].read(min(remain,1024**2))
                    if not chunk:
                        raise ValueError("Передача файла прервалась.")
                    f.write(chunk)
                    remain -= len(chunk)
            data = process(path,mode,os.getenv("OCR_ENGINE","auto"),os.getenv("OCR_LANGUAGE","ru"))
        data["file"] = name
        return response(start,"200 OK",data)
    except Exception as exc:
        return response(start,"422 Unprocessable Entity",{"error":str(exc)})


if __name__ == "__main__":
    print("OCR API http://127.0.0.1:8000",flush=True)
    with make_server("127.0.0.1",8000,app) as server:
        server.serve_forever()

