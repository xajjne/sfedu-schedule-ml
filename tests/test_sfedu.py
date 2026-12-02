import json
import os
import tempfile
import unittest
import zipfile
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont

from dococr.layout import optical_table
from dococr.readers import cell, section
from dococr.pipeline import process
from dococr.schedule import parse_schedule
from dococr.sfedu import build, write_problem_list
from dococr.sfedu_catalog import CATALOG, course_info, departments, file_links, parse_html
from dococr.timetable import add_day_view, slot_grid
from dococr.paddle_layout import table_cells


class CatalogTests(unittest.TestCase):
    def test_one_course_file_preserves_levels(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            inputs = []
            for level,group in (("бакалавриат","26ФЖ-42.03.02.01-о1"),("магистратура","26ФЖ-42.04.02.01-о1")):
                path = root/f"1 курс {level}.xlsx"
                book = Workbook()
                book.active.append(["День","Время",group])
                book.active.append(["Понедельник","8.00-9.35","История"])
                book.save(path)
                inputs.append(path)
            report = build(root/"out",local=inputs,department_name="Институт")
            exports = report["departments"][0]["exports"]
            self.assertEqual(len(exports),1)
            self.assertTrue(exports[0].endswith("/courses/local/course-1.json"))
            result = json.loads((root/"out"/exports[0]).read_text(encoding="utf-8"))
            self.assertEqual(result["levels"],["bachelor","master"])
            self.assertEqual([doc["level"] for doc in result["documents"]],["bachelor","master"])

    def test_problem_list_groups_by_course_and_format(self):
        document = dict(name="scan.pdf",courses=[3],format="PDF (скан) в ZIP",programs=["40.03.01"],
                        lessons=0,review=2,unparsed_pages=1,slots_unknown=0,groups_without_program=0,
                        course_unresolved=0,level_unresolved=0)
        department = dict(name="Юридический факультет",errors=[],
                          files=[dict(title="pack.zip",courses=[3],documents=[document],
                                      errors=[dict(name=document["name"],error="Не распознано ни одного занятия.")])])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"problems.md"
            self.assertEqual(write_problem_list(path,[department]),1)
            report = path.read_text(encoding="utf-8")
        self.assertIn("## Юридический факультет",report)
        self.assertIn("3 курс · PDF (скан) в ZIP",report)
        self.assertIn("40.03.01",report)

    def test_numbered_groups_with_program_and_day_above_group_headers(self):
        part = section("page:1")
        part["tables"] = [dict(title="",cells=[
            cell(1,1,"П\nО\nН\nЕ\nД\nЕ\nЛ\nЬ\nН\nИ\nК",3),cell(1,2,"Время"),cell(1,3,"1 курс"),
            cell(2,3,"1 группа (05.03.01)"),cell(2,4,"2 группа (21.05.02)"),
            cell(3,2,"8.00-9.35"),cell(3,3,"География"),cell(3,4,"Геология"),
        ])]
        data = parse_schedule([part])
        self.assertEqual(data["review"],[])
        self.assertEqual([(e["groups"],e["weekday"]) for e in data["lessons"]],
                         [(["1 группа"],"понедельник"),(["2 группа"],"понедельник")])
        self.assertEqual([d["programs"][0]["code"] for d in data["groups"]],["05.03.01","21.05.02"])

    def test_weekdays_as_columns_with_split_text(self):
        part = section("page:1","Направление 46.03.02 Документоведение")
        part["tables"] = [dict(title="",cells=[
            cell(1,1,"1 к 1 гр"),cell(1,2,"Понедельник"),cell(1,3,"Вторник"),
            cell(2,1,"8.00-9.35"),cell(2,2,"История государственных"),
            cell(3,2,"учреждений России"),cell(4,1,"9.50-11.25"),cell(4,3,"Иностранный язык"),
        ])]
        data = parse_schedule([part])
        self.assertEqual(data["review"],[])
        self.assertEqual([(e["weekday"],e["subject"]) for e in data["lessons"]],
                         [("понедельник","История государственных учреждений России"),("вторник","Иностранный язык")])
        self.assertEqual(data["groups"][0]["programs"][0]["code"],"46.03.02")

    def test_matrix_with_vertical_weekday_and_named_tracks(self):
        part = section("page:1")
        part["tables"] = [dict(title="",cells=[
            cell(1,1,'"Утверждаю"\nАкадемия архитектуры и искусств\nМА-12 (АСП)',1,4),
            cell(2,1,"День\nИК\nН\nЬ\nЛ\nЕ\nД\nЕ\nН\nО\nП",3),
            cell(2,2,"Время"),cell(2,3,"Пары"),cell(2,4,"МА- 12 (АСП)"),
            cell(3,2,"8.00-9.35"),cell(3,3,"1"),cell(3,4,"История искусства"),
            cell(4,2,"9.50-11.25"),cell(4,3,"2"),cell(4,4,"Архитектура"),
        ])]
        result = parse_schedule([part])
        self.assertEqual(result["review"],[])
        self.assertEqual([(e["groups"],e["weekday"],e["slot"],e["group_levels"]) for e in result["lessons"]],
                         [(["МА-12"],"понедельник","1",{}),(["МА-12"],"понедельник","2",{})])

    def test_dated_cards_and_exam_without_printed_end(self):
        group = "25ПП-44.04.01.01-о1"
        part = section("page:1",f"2026-2027 уч.г.\nГруппа {group}")
        part["tables"] = [
            dict(title="",cells=[cell(1,1,"ПН07.09"),cell(1,2,"ВТ08.09"),
                                 cell(2,1,"08:00–09:35 · Практ.\nМодуль «Право»\nИванов И.И.")]),
            dict(title="",cells=[cell(1,1,"дата",2),cell(1,2,"время проведения",2),
                                 cell(1,3,"уровень образования"),cell(1,4,"магистратура"),
                                 cell(2,3,"группа"),cell(2,4,group),
                                 cell(3,1,"24.10.2026",3),cell(3,2,"9.50",3),
                                 cell(3,3,"Название дисциплины"),cell(3,4,"Модуль «Право»"),
                                 cell(4,3,"Форма проведения"),cell(4,4,"экзамен"),
                                 cell(5,3,"Место проведения"),cell(5,4,"ауд. 134")])]
        data = add_day_view(parse_schedule([part]))
        self.assertEqual(data["review"],[])
        first,exam = data["lessons"]
        self.assertEqual((first["date"],first["kind"],first["groups"]),("2026-09-07","практика",[group]))
        self.assertEqual((exam["event_type"],exam["date"],exam["start"],exam["end"],exam["room"]),
                         ("assessment","2026-10-24","09:50",None,"134"))
        self.assertEqual(data["groups"][0]["programs"][0]["code"],"44.04.01")

    def test_explicit_date_ranges_split_a_cell_into_lessons(self):
        part = section("sheet:2 курс")
        part["tables"] = [dict(title="",cells=[
            cell(1,1,"День",2),cell(1,2,"Время",2),
            cell(1,3,"2 курс (с 01.09.2026 по 30.12.2026)"),cell(2,3,"25ФЖ-42.03.02.01-о1"),
            cell(3,1,"Пт"),cell(3,2,"08:00–09:35"),
            cell(3,3,"Введение в языкознание (8 Л_по 23.10) / Русская речь (8 Л_с 30.10)"),
        ])]
        result = add_day_view(parse_schedule([part]))
        self.assertEqual(result["review"],[])
        self.assertEqual([(e["subject"],e["valid_from"],e["valid_to"]) for e in result["lessons"]],
                         [("Введение в языкознание","2026-09-01","2026-10-23"),
                          ("Русская речь","2026-10-30","2026-12-30")])
        dates = {day["date"]:day["slots"][0]["lesson_indices"] for day in result["days"]}
        self.assertEqual(dates["2026-10-23"],[0])
        self.assertEqual(dates["2026-10-30"],[1])

    def test_bell_grid_continues_after_small_variation(self):
        observed = [[["08:00","09:35"]],[["09:50","11:25"]],[["09:50","11:26"]],[["11:55","13:30"]]]
        grid = slot_grid([],observed+[observed[1]])
        self.assertEqual(grid[3],("11:55","13:30","inferred"))

    def test_paddle_table_reconstructs_merged_cells(self):
        result, = table_cells("<table><tr><th rowspan='2'>Дни</th><td>1-я<br>08:00</td></tr>"
                              "<tr><td>09:50</td><td>Физика</td></tr></table>")
        self.assertEqual([(c["row"],c["col"],c["rowspan"],c["text"]) for c in result],
                         [(1,1,2,"Дни"),(1,2,1,"1-я\n08:00"),(2,2,1,"09:50"),(2,3,1,"Физика")])

    def test_invalid_course_period_is_reported_once(self):
        part = section("sheet:2 курс")
        part["tables"] = [dict(title="",cells=[
            cell(1,1,"День",2),cell(1,2,"Время",2),
            cell(1,3,"2 курс (с 01.09.2026 по 22.06.2026)"),
            cell(2,3,"25ФЖ-42.03.02.01-о1"),
            cell(3,1,"Пн",2),cell(3,2,"08:00–09:35"),cell(3,3,"История"),
            cell(4,2,"09:50–11:25"),cell(4,3,"Физика"),
        ])]
        result = parse_schedule([part])
        self.assertEqual(len(result["lessons"]),2)
        self.assertEqual(len(result["review"]),1)
        self.assertEqual(result["review"][0]["group_courses"],{"25ФЖ-42.03.02.01-о1":2})

    def test_duplicate_book_is_split_by_course_without_repeating_lessons(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = Workbook()
            for term, group, subject in [(1,"26ФЖ-42.03.02.01-о1","Литература"),
                                          (2,"25ФЖ-42.03.02.01-о1","История")]:
                sheet = book.active if term==1 else book.create_sheet()
                sheet.title = f"{term} курс"
                sheet.append(["День","Время",group])
                sheet.append(["Пн","08:00–09:35",subject])
            first,second = root/"1 курс бак.pdf.xlsx",root/"2 курс бак.pdf.xlsx"
            book.save(first)
            second.write_bytes(first.read_bytes())
            report = build(root/"out",local=[first,second],department_name="Институт")
            dept = report["departments"][0]
            self.assertTrue(dept["files"][1]["duplicates"])
            self.assertEqual(len(dept["exports"]),2)
            for filename in dept["exports"]:
                export = json.loads((root/"out"/filename).read_text("utf-8"))
                self.assertEqual(len(export["documents"]),1)
                lessons = export["documents"][0]["schedule"]["lessons"]
                self.assertEqual([e["subject"] for e in lessons],
                                 ["Литература" if export["course"]==1 else "История"])

    @unittest.skipUnless(os.name=="nt","Windows OCR")
    def test_scanned_pdf_with_merged_day_and_window(self):
        image = Image.new("RGB",(1260,470),"white")
        drawing = ImageDraw.Draw(image)
        font = ImageFont.truetype("arial.ttf",34)
        xs,ys = [20,250,405,805,1235],[30,120,225,330,430]
        for x in xs:
            drawing.line((x,ys[0],x,ys[-1]),fill="black",width=3)
        for j,y in enumerate(ys):
            drawing.line((xs[1] if j in (2,3) else xs[0],y,xs[-1],y),fill="black",width=3)
        rows = [("День","Пара","Группа ИТ-21","Группа ИТ-22"),
                ("Понедельник","1","Физика","Химия"),("","2","","Математика"),("","3","История","Информатика")]
        for i,row in enumerate(rows):
            for x,value in zip(xs,row):
                drawing.text((x+12,ys[i]+26),value,font=font,fill="black")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"scan.pdf"
            image.save(path,resolution=135)
            result = add_day_view(process(path,"schedule","windows"))
        self.assertEqual(result["pages"][0]["table_geometry"],"image_grid")
        self.assertEqual(result["review"],[])
        self.assertEqual([e["subject"] for e in result["lessons"]],
                         ["Физика","Химия","Математика","История","Информатика"])
        day = next(day for day in result["days"] if day["group"]=="ИТ-21")
        self.assertEqual(day["weekday"],"понедельник")
        self.assertEqual([(s["number"],s["kind"]) for s in day["slots"]],
                         [(1,"lesson"),(2,"window"),(3,"lesson")])

    def test_catalog_to_json(self):
        landing = '<select name="esEsId"><option value="">Выберите подразделение</option><option value="930">Академия</option><option value="940">Институт</option></select>'
        listing = """<h2>Осенний семестр</h2><ul>
        <li>маг.1 - <a href="/dl/10">Группы.zip</a></li>
        <li>2 курс - <a href="/dl/bad">2 курс.pdf</a></li></ul>
        <h2>Весенний семестр</h2><div>Файлы для весеннего семестра не найдены.</div>
        <p>Расписания институтов Инженерно-технологической академии</p><a href="https://iktib.sfedu.ru">ИКТИБ</a>"""
        x = Workbook()
        for row in [["День","Группа","№ пары","Дисциплина"],["Пн","А-2",1,"Физика"],["Пн","А-2",3,"Математика"]]:
            x.active.append(row)
        book = BytesIO()
        x.save(book)
        archive = BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("Вложения/Расписание.xlsx",book.getvalue())
        responses = {CATALOG:landing.encode(),
            CATALOG+"?esEsId=930&tfTfId=1":listing.encode(),
            CATALOG+"?esEsId=940&tfTfId=1":"<p>Файлы не найдены.</p>".encode(),
            "https://sfedu.ru/dl/10":archive.getvalue(),
            "https://sfedu.ru/dl/bad":b"<html>error</html>"}
        with tempfile.TemporaryDirectory() as folder, patch("dococr.sfedu.fetch",side_effect=lambda url,limit:(responses[url],Message())):
            root = Path(folder)
            report = build(root)
            self.assertFalse(report["complete"])
            self.assertEqual(report["file_count"],2)
            self.assertEqual(len(report["external_sites"]),1)
            dep,empty = report["departments"]
            self.assertEqual(empty["errors"],[])
            self.assertEqual(empty["files"],[])
            self.assertIn("errors",dep["files"][1])
            self.assertTrue((root/dep["files"][0]["original"]).is_file())
            extracted = root/dep["files"][0]["extracted"]
            self.assertEqual(extracted,root/"originals"/"Группы")
            self.assertEqual((extracted/"Вложения"/"Расписание.xlsx").read_bytes(),book.getvalue())
            export = json.loads((root/dep["exports"][0]).read_text(encoding="utf8"))
            self.assertEqual((export["level"],export["course"]),("master",1))
            d = export["documents"][0]["schedule"]
            slots = d["days"][0]["slots"]
            self.assertEqual([(s["number"],s["kind"]) for s in slots],[(1,"lesson"),(2,"window"),(3,"lesson")])
            self.assertEqual(d["lessons"][slots[2]["lesson_indices"][0]]["subject"],"Математика")

    def test_archive_inside_archive_and_unsafe_paths(self):
        nested = BytesIO()
        with zipfile.ZipFile(nested,"w") as z:
            z.writestr("Примечание.txt","Текст")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root/"Входные документы.zip"
            with zipfile.ZipFile(archive,"w") as z:
                z.writestr("Подпапка/Вложенный.zip",nested.getvalue())
                z.writestr("../Вне папки.txt","Текст")
            for _ in range(2):
                report = build(root/"out",local=[archive],department_name="Институт")
                record = report["departments"][0]["files"][0]
                extracted = Path(record["extracted"])
                self.assertEqual(extracted,root/"Входные документы")
                self.assertTrue((extracted/"Подпапка"/"Вложенный"/"Примечание.txt").is_file())
                self.assertFalse((root/"Вне папки.txt").exists())
                self.assertIn("Небезопасный путь",record["errors"][-1]["error"])

    def test_classification_and_layout_change(self):
        self.assertEqual(course_info("Бак 1к-2м-ос-26-исп.pdf"),([1],["bachelor"]))
        self.assertEqual(course_info("маг.2 - Магистры 2 курс"),([2],["master"]))
        self.assertEqual(course_info("1–4 курсы"),([1,2,3,4],[]))
        tree = parse_html("<select id='esEsId'><option value='123'>Факультет</option></select>".encode("cp1251"))
        self.assertEqual(departments(tree),{"123":"Факультет"})
        with self.assertRaises(ValueError):
            file_links(tree,CATALOG)

    def test_ocr_matrix_and_windows(self):
        for middle in ("В.Н. Физика","По выбору: Физика или Химия"):
            with self.subTest(middle=middle):
                lines=[]
                for r,row in enumerate([["День","Пара","Группа 2.1"],["Пн","1","История"],["","2",middle],["","3","Алгебра"]]):
                    for x,word in zip([30,210,550],row):
                        if word:
                            lines.append(dict(text=word,box=[x,r*40,x+90,r*40+25]))
                p=section("page:1")
                p["tables"]=optical_table(lines)
                d=add_day_view(parse_schedule([p]))
                if middle.startswith("В.Н."):
                    lower=next(day for day in d["days"] if day["week"]=="lower")
                    upper=next(day for day in d["days"] if day["week"]=="upper")
                    self.assertEqual(lower["slots"][1]["kind"],"window")
                    self.assertEqual(upper["slots"][1]["kind"],"lesson")
                else:
                    self.assertEqual(len(d["review"]),1)
                    self.assertFalse(any(z["kind"]=="window" for day in d["days"] for z in day["slots"]))
