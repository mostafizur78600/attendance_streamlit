import unittest
import pandas as pd
from engine import *

class EngineTests(unittest.TestCase):
    def day(self, shift, pin, pout, status="P", reported="07:00"):
        return calculate_day(shift,pin,pout,status,reported)

    def test_screenshot(self):
        d=self.day("10-19","11:00:05","19:00:57")
        self.assertEqual(fmt(d["Working Seconds"]),"08:00:52")
        self.assertEqual(fmt(d["Difference Seconds"]),"01:00:52")
        self.assertEqual(fmt(d["Late Seconds"]),"01:00:05")
        self.assertEqual(d["Early Seconds"],0)

    def test_late_early(self):
        d=self.day("10:30-18:30","10:40","18:00")
        self.assertEqual((d["Late Seconds"],d["Early Seconds"],d["Working Seconds"]),(600,1800,26400))

    def test_after_shift(self):
        d=self.day("10:30-18:30","10:28:48","18:31:57")
        self.assertEqual((d["Late Seconds"],d["Early Seconds"],d["Extra Seconds"]),(0,0,117))

    def test_overnight(self):
        d=self.day("22:00PM-06:00AM","22:10","05:50")
        self.assertEqual((d["Late Seconds"],d["Early Seconds"],d["Working Seconds"]),(600,600,27600))

    def test_midnight_shift_end(self):
        d=self.day("17:00-24:00","17:00","00:01:15")
        self.assertEqual((d["Working Seconds"],d["Early Seconds"],d["Extra Seconds"]),(25275,0,75))

    def test_overnight_early_before_midnight(self):
        d=self.day("22:00-06:00","21:55","23:55")
        # With only clock values, a 23:55 exit is nearer to 06:00 next day
        # on the same shift night, not the following evening.
        self.assertEqual(d["Working Seconds"],7200)
        self.assertEqual(d["Early Seconds"],21900)

    def test_missing_out(self):
        d=self.day("10:30-18:30","10:40","00:00")
        self.assertEqual(d["Late Seconds"],600)
        self.assertIsNone(d["Early Seconds"])
        self.assertIsNone(d["Working Seconds"])
        self.assertTrue(d["Missing Punch"])

    def test_missing_in(self):
        d=self.day("10:30-18:30","00:00","18:00")
        self.assertEqual(d["Early Seconds"],1800)
        self.assertIsNone(d["Late Seconds"])
        self.assertTrue(d["Missing Punch"])

    def test_off(self):
        d=self.day("WO","00:00","00:00","WO","00:00")
        self.assertEqual(d["Working Seconds"],0)
        self.assertFalse(d["Missing Punch"])

    def test_flexible(self):
        d=self.day("Flexibel","10:00","18:00")
        self.assertEqual(d["Working Seconds"],28800)
        self.assertIsNone(d["Late Seconds"])

    def test_bad_order(self):
        d=self.day("10-19","18:00","10:00")
        self.assertIsNone(d["Working Seconds"])
        self.assertIn("ambiguous",d["Review"])

    def test_seconds_threshold(self):
        d=pd.DataFrame([dict(self.day("10-19","10:00:01","19:00"),Status="P")])
        d=apply_thresholds(d)
        self.assertEqual(summarize(d)["Total Late"],"00:00:01")
        self.assertEqual(summarize(d)["Late Records"],1)
        self.assertEqual(summarize(apply_thresholds(d,1))["Late Records"],0)

if __name__=="__main__":
    unittest.main()
