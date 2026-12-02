import io
import json
import os
import tempfile
import unittest
from datetime import time
from pathlib import Path
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from dococr.api import app
from dococr.pipeline import process
from dococr.readers import cell, section
from dococr.schedule import parse_schedule


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def excel(self):
        w = Workbook()
        sheet = w.active
        sheet.title = "Осень"
        sheet.append(["День","Группа","Начало","Конец","Дисциплина","Аудитория"])
        sheet.append(["Пн","ИТ-21",time(8),time(9,35),"Алгебра","121/2"])
        sheet.append([None,"ИТ-22",time(10),time(11,35),"Физика","301"])
        sheet.merge_cells("A2:A3")
        path = self.root/"сетка.xlsx"
        w.save(path)
        return path

    def test_excel_and_merge(self):
        data = process(self.excel(),"schedule")
        self.assertFalse(data["review"])
        self.assertEqual([(e["weekday"],e["start"],e["room"]) for e in data["lessons"]],
                         [("понедельник","08:00","121/2"),("понедельник","10:00","301")])

    def test_word_table(self):
        d = Document()
        t = d.add_table(rows=2,cols=4)
        for r, values in zip(t.rows,[["День","Группа","Время","Дисциплина"],["вт","Б-1","11:00–12:30","Право"]]):
            for c,v in zip(r.cells,values):
                c.text=v
        path=self.root/"table.docx"
        d.save(path)
        self.assertEqual(process(path,"schedule")["lessons"][0]["subject"],"Право")

    def test_calendar_merged_groups_and_review(self):
        part = section("page:1")
        part["tables"] = [dict(title="",cells=[cell(1,1,"09.11.26 – 15.11.26"),cell(1,2,"Верхняя неделя")]),
                          dict(title="2 модуль (9 ноября – 15 ноября)",cells=[
                              cell(1,1,"День"),cell(1,2,"Время"),cell(1,3,"Группа 2.1"),cell(1,4,"Группа 2.2"),
                              cell(2,1,"КИНЬЛЕДЕНОП",2),cell(2,2,"800-845\n850-935"),
                              cell(2,3,"В.Н. Экономика (л) Иванов А.А. ауд.121/2",cs=2),
                              cell(3,2,"950-1035"),cell(3,3,"По выбору: Физика (с) Алгебра (с)")])]
        result=parse_schedule([part])
        self.assertEqual(len(result["review"]),1)
        entry=result["lessons"][0]
        self.assertEqual((entry["groups"],entry["week"],entry["valid_to"],entry["room"]),
                         (["2.1","2.2"],"upper","2026-11-15","121/2"))
        self.assertEqual(entry["intervals"],[["08:00","08:45"],["08:50","09:35"]])

    def test_http(self):
        path=self.excel()
        data=path.read_bytes()
        env={}
        setup_testing_defaults(env)
        env.update(PATH_INFO="/v1/extract",REQUEST_METHOD="POST",QUERY_STRING=urlencode({"filename":path.name,"mode":"schedule"}),
                   CONTENT_LENGTH=str(len(data)))
        env["wsgi.input"]=io.BytesIO(data)
        status=[]
        result=json.loads(b"".join(app(env,lambda s,_:status.append(s))))
        self.assertEqual(status,["200 OK"])
        self.assertEqual(result["file"],path.name)
        self.assertEqual(len(result["lessons"]),2)

    @unittest.skipUnless(os.name=="nt","Local Windows OCR")
    def test_image_and_scanned_pdf(self):
        im=Image.new("RGB",(1300,350),"white")
        draw=ImageDraw.Draw(im)
        font=ImageFont.truetype("arial.ttf",44)
        for i,s in enumerate(["РАСПИСАНИЕ","История России","Аудитория 220"]):
            draw.text((25,25+85*i),s,font=font,fill="black")
        for ext in ["png","pdf"]:
            with self.subTest(ext=ext):
                path=self.root/("scan."+ext)
                im.save(path,resolution=180)
                data=process(path,"document","windows")
                self.assertIn("история россии",data["sections"][0]["text"].lower())


if __name__ == "__main__":
    unittest.main()

