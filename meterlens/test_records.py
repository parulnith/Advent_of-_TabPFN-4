import io
import unittest
from datetime import datetime
from openpyxl import load_workbook
from app import app
import fleet


class RecordsTests(unittest.TestCase):
    def setUp(self):
        self.client=app.test_client()

    def test_dashboard_and_data(self):
        home=self.client.get("/").text
        self.assertNotIn('id="stats"',home)
        self.assertIn('href="/data" target="_blank"',home)
        page=self.client.get("/data?meter=M-1018&day=2025-03-03").text
        self.assertIn("Only phase Y is connected",page)
        self.assertIn("48 rows",page)
        for bad in ("meter=unknown","day=2025-06-01","sheet=unknown"):
            self.assertEqual(self.client.get("/data?"+bad).status_code,400)
        for sheet in ("monthly","network","service","connections"):
            self.assertEqual(self.client.get("/data?sheet="+sheet).status_code,200)

    def test_meter_export(self):
        response=self.client.get("/data.xlsx?meter=M-1018")
        book=load_workbook(io.BytesIO(response.data),read_only=True)
        self.assertEqual([ws.max_row-1 for ws in book.worksheets[:2]],[4320,36])
        self.assertEqual(book["Connections"].max_row,1001)
        self.assertEqual(book["Network demand"].max_row,1097)
        rows=list(book.worksheets[0].values)[1:]
        self.assertEqual(rows[0][1],datetime(2025,3,3))
        self.assertEqual(rows[-1][1],datetime(2025,5,31,23,30))
        for row,source in zip(rows,fleet.readings()[17].reshape(-1,7)):
            self.assertEqual(row[0],"M-1018")
            self.assertEqual(row[2:],tuple(source.astype(float).round(4)))
        book.close()
