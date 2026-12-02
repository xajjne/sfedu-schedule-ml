import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from .pipeline import ENGINES, MODES, process


def main():
    if sys.argv[1:2] == ["sfedu"]:
        from .sfedu import main as collect
        sys.exit(collect(sys.argv[2:]))
    parser = argparse.ArgumentParser(description="Распознавание документов и извлечение расписаний")
    parser.add_argument("file",type=Path)
    parser.add_argument("--mode",choices=MODES,default="document")
    parser.add_argument("--engine",choices=ENGINES,default="auto")
    parser.add_argument("--language",default="ru")
    parser.add_argument("--force-ocr",action="store_true",help="Распознать даже цифровые страницы PDF")
    parser.add_argument("-o","--output",type=Path,help="Файл JSON в UTF-8. По умолчанию stdout.")
    args = parser.parse_args()
    tmp = None
    try:
        if args.output and args.output.resolve() == args.file.resolve():
            raise ValueError("Выберите отдельный путь для результата.")
        result = process(args.file,args.mode,args.engine,args.language,args.force_ocr)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w",dir=args.output.parent,encoding="utf-8",delete=False) as out:
                tmp = Path(out.name)
                json.dump(result,out,ensure_ascii=False,indent=2)
            os.replace(tmp,args.output)
        else:
            sys.stdout.reconfigure(encoding="utf-8")
            print(json.dumps(result,ensure_ascii=False,indent=2))
    except Exception as exc:
        parser.exit(1,f"Ошибка: {exc}\n")
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

