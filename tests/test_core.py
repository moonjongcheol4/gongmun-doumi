"""품의 쪽 금액·날짜가 convert.py 와 같은 규칙을 쓰는지 (실행: python -m unittest discover tests)"""
import datetime
import unittest

import convert
import core

TODAY = datetime.date(2026, 12, 9)


class PumuiMoneyTest(unittest.TestCase):
    def budget(self, price):
        return core.budget_text([core.Row(name="x", price=price)])

    def test_same_as_gongmun(self):
        self.assertEqual(self.budget(1500), "금1,500원(금일천오백원)")      # 사용자 결정(2026-12-15): '일천'
        for n in (900, 11000, 147610, 14210890, 100000000):
            with self.subTest(n=n):
                self.assertEqual(self.budget(n), convert.convert_money(str(n))[1])

    def test_empty_table(self):
        self.assertEqual(core.budget_text([]), "금0원(금영원)")


class PumuiDateTest(unittest.TestCase):
    def test_free_text(self):
        for text, want in {
            "12월 21일": "2026. 12. 21.(월)",
            "12/21": "2026. 12. 21.(월)",
            "1월 5일": "2027. 1. 5.(화)",
            "2026. 12. 21.(화)": "2026. 12. 21.(월)",
            "12월 21일~22일": "2026. 12. 21.(월) ~ 12. 22.(화)",
            "12월 30일 ~ 1월 2일": "2026. 12. 30.(수) ~ 2027. 1. 2.(토)",
            "12월 21일 14시 30분": "2026. 12. 21.(월) 14:30",
            "2월 30일": "2월 30일",
            "2학기 중": "2학기 중",
            "": "",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(core.format_date(text, TODAY), want)


if __name__ == "__main__":
    unittest.main()
