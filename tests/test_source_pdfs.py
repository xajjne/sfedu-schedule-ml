"""Run optionally with OCR_SOURCE_DIR pointing to the original three PDFs."""
import os
import unittest
from pathlib import Path
from dococr.pipeline import process


@unittest.skipUnless(os.getenv("OCR_SOURCE_DIR"),"Set OCR_SOURCE_DIR to run source-specific checks")
class SourceTests(unittest.TestCase):
    def test_course_schedules(self):
        source = Path(os.environ["OCR_SOURCE_DIR"])
        for course, pages in [(1,14),(2,12),(3,10)]:
            path, = source.glob(f"*{course}к-*.pdf")
            with self.subTest(course=course):
                data = process(path,"schedule")
                self.assertEqual(len(data["pages"]),pages)
                self.assertEqual(len(data["calendar"]),20)
                self.assertEqual(sum("curriculum" in p["role"] for p in data["pages"]),3)
                self.assertTrue(all(e["intervals"] and e["groups"] and e["subject"] for e in data["lessons"]))
                self.assertTrue(all(e["issues"] and e["raw"] for e in data["review"]))
                if course == 1:
                    saturday = [e for e in data["lessons"] if e["source"].startswith("page:7/") and
                                e["groups"]==["1.6"] and e["start"]=="09:50"]
                    self.assertEqual({(e["subject"],e["week"],e["room"],e["end"]) for e in saturday},
                                     {("ИКТ","lower","219","11:25"),("История России","upper","220","11:25")})
                    extra = [e for e in data["lessons"] if e["source"].startswith("page:14/table:2/")]
                    self.assertEqual(len(extra),6)
                    self.assertTrue(all(e["subject"]=="Основы российской государственности" for e in extra))
                if course == 2:
                    e = next(e for e in data["lessons"] if e["subject"]=="Логика и теория аргументации" and e["kind"]=="лекция")
                    self.assertEqual((len(e["groups"]),e["start"],e["end"],e["room"]),(6,"08:00","09:35","407"))
                if course == 3:
                    self.assertTrue(any(e["groups"] and e["valid_to"]=="2026-12-28" for e in data["lessons"]))
                    self.assertTrue(any(e["groups"] and e["valid_to"]=="2027-01-10" for e in data["lessons"]))

