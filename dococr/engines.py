import json
import os
import subprocess
import tempfile
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageOps


@lru_cache(maxsize=2)
def paddle_model(language, preserve_geometry=False):
    tools = Path(__file__).resolve().parents[1]/".ocr-tools"
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME",str(tools/"paddle"))
    from paddleocr import PaddleOCR

    options = {"device": os.getenv("OCR_DEVICE", "cpu"), "use_doc_orientation_classify": not preserve_geometry,
               "use_doc_unwarping": False, "use_textline_orientation": True, "enable_mkldnn":False}
    if language.lower() in {"ru", "ru-ru", "uk", "be"}:
        model_root = Path(os.getenv("OCR_PADDLE_MODELS_DIR",tools/"paddle-models"))
        models = {"text_detection":"PP-OCRv5_mobile_det",
                  "text_recognition":"eslav_PP-OCRv5_mobile_rec",
                  "textline_orientation":"PP-LCNet_x1_0_textline_ori"}
        if not preserve_geometry:
            models["doc_orientation_classify"] = "PP-LCNet_x1_0_doc_ori"
        if all((model_root/name/"inference.pdiparams").is_file() for name in models.values()):
            for key,name in models.items():
                options[f"{key}_model_name"] = name
                options[f"{key}_model_dir"] = str(model_root/name)
            return PaddleOCR(**options)
        return PaddleOCR(text_detection_model_name="PP-OCRv5_server_det",
                         text_recognition_model_name="eslav_PP-OCRv5_mobile_rec", **options)
    return PaddleOCR(lang=language, ocr_version="PP-OCRv5", **options)


def tesseract_lines(image, language):
    runtime = Path(os.getenv("OCR_TESSERACT_DIR",Path(__file__).resolve().parents[1]/".ocr-tools"/"tesseract")).resolve()
    lang = {"ru":"rus","ru-ru":"rus","en":"eng","en-us":"eng"}.get(language.lower(),language)
    if not (runtime/f"{lang}.traineddata").is_file():
        raise ValueError(f"Нет локальной модели Tesseract {lang}.traineddata в {runtime}.")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder,"page.png")
        image.save(file)
        cmd = ["node",str(Path(__file__).with_name("tesseract_ocr.cjs")),str(runtime),str(file),lang]
        proc = subprocess.run(cmd,capture_output=True,timeout=120)
    if proc.returncode:
        raise ValueError("Tesseract: "+proc.stderr.decode("utf-8","replace").strip()[:350])
    lines = defaultdict(list)
    for line in proc.stdout.decode("utf-8").splitlines()[1:]:
        values = line.split("\t",11)
        if len(values)!=12 or values[0]!="5" or not values[11].strip():
            continue
        x,y,w,h = map(int,values[6:10])
        lines[tuple(values[1:5])].append(dict(text=values[11],box=[x,y,x+w,y+h],confidence=float(values[10])/100))
    return [dict(text=" ".join(w["text"] for w in words),words=words) for words in lines.values()]


def recognize(image, engine, language, preserve_geometry=False):
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((4000, 4000), Image.Resampling.LANCZOS)
    if image.convert("L").getextrema() == (255, 255):
        return [], []
    if engine == "auto":
        engine = "windows" if os.name == "nt" else "paddle"
    if engine=="tesseract":
        lines = tesseract_lines(image,language)
    elif engine == "paddle":
        try:
            import numpy as np
            result = next(iter(paddle_model(language,preserve_geometry).predict(np.asarray(image)[:, :, ::-1].copy())))
        except ImportError as exc:
            raise ValueError("Для Paddle установите paddlepaddle и paddleocr. См. README.") from exc
        lines = [{"text": t, "confidence": float(s), "box": list(map(int, b))}
                 for t, s, b in zip(result["rec_texts"], result["rec_scores"], result["rec_boxes"])]
    else:
        if os.name != "nt":
            raise ValueError("Движок windows доступен в Windows. Выберите paddle.")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "page.png")
            image.save(path)
            command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                       "-File", str(Path(__file__).with_name("windows_ocr.ps1")), str(path), language]
            proc = subprocess.run(command, capture_output=True, timeout=120)
        if proc.returncode:
            detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ValueError("Windows OCR: " + (detail[0] if detail else "ошибка запуска")) 
        lines = json.loads(proc.stdout.decode("utf-8-sig"))
    warnings = []
    if not lines:
        warnings.append("На изображении не удалось прочитать текст.")
    if not preserve_geometry and any(line.get("confidence", 1) < .82 for line in lines):
        warnings.append("Есть строки с оценкой PaddleOCR ниже 0.82. Сверьте с изображением.")
    return lines, warnings

