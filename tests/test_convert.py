"""금액·날짜 변환 테스트 (한글 없이 실행)."""
import unittest
from datetime import date

import convert as c


class MoneyTest(unittest.TestCase):
    def test_real_examples_from_design(self):
        # 설계서·실제 공문에 나온 예
        self.assertEqual(c.convert_money("416690"), (True, "금416,690원(금사십일만육천육백구십원)"))
        self.assertEqual(c.convert_money("416,690"), (True, "금416,690원(금사십일만육천육백구십원)"))
        self.assertEqual(c.convert_money("14210890"), (True, "금14,210,890원(금일천사백이십일만팔백구십원)"))
        self.assertEqual(c.convert_money("157,900"), (True, "금157,900원(금십오만칠천구백원)"))

    def test_korean_reading(self):
        cases = {
            1: "일", 10: "십", 11: "십일", 100: "백", 110: "백십", 1000: "일천", 1001: "일천일",
            10000: "일만", 10500: "일만오백", 40700: "사만칠백", 100000: "십만",
            1000000: "백만", 10000000: "일천만", 100000000: "일억", 120000000: "일억이천만",
            1000010000: "십억일만", 3_0000_0000_0005: "삼조오",
        }
        for n, want in cases.items():
            with self.subTest(n=n):
                self.assertEqual(c.number_to_korean(n), want)

    def test_option_no_il_before_cheon(self):
        self.assertEqual(c.number_to_korean(14210890, il_before_cheon=False), "천사백이십일만팔백구십")

    def test_option_jeong(self):
        self.assertEqual(c.convert_money("157900", jeong=True), (True, "금157,900원(금십오만칠천구백원정)"))

    def test_accepts_won_and_geum(self):
        for t in ["금416,690원", "416,690원", " 416690 ", "금 416690", "416,690원정"]:
            with self.subTest(t=t):
                self.assertEqual(c.convert_money(t)[1], "금416,690원(금사십일만육천육백구십원)")

    def test_already_converted_again(self):
        done = "금416,690원(금사십일만육천육백구십원)"
        self.assertEqual(c.convert_money(done), (True, done))

    def test_errors(self):
        self.assertEqual(c.convert_money("")[0], False)
        self.assertIn("마침표", c.convert_money("금40.700원")[1])   # 실제 공문에서 발견된 실수
        self.assertIn("쉼표", c.convert_money("41,6690")[1])
        self.assertFalse(c.convert_money("0")[0])
        self.assertFalse(c.convert_money("사만원")[0])
        self.assertFalse(c.convert_money("12.5")[0])
        self.assertFalse(c.convert_money("-500")[0])
        self.assertFalse(c.convert_money("1" + "0" * 16)[0])


class DateTest(unittest.TestCase):
    TODAY = date(2026, 12, 7)

    def conv(self, t):
        return c.convert_date(t, today=self.TODAY)

    def test_design_examples(self):
        for t in ["6/10", "6.10", "2026-6-10"]:
            with self.subTest(t=t):
                self.assertEqual(self.conv(t), (True, "2026. 6. 10.(수)"))

    def test_more_shapes(self):
        for t in ["2026.6.10", "2026. 6. 10.", "2026/06/10", "06/10", "6. 10.", "6월 10일",
                  "2026년 6월 10일", " 6/10 "]:
            with self.subTest(t=t):
                self.assertEqual(self.conv(t), (True, "2026. 6. 10.(수)"))

    def test_weekday_recomputed(self):
        # 틀린 요일이 붙어 있어도 다시 계산
        self.assertEqual(self.conv("2026. 6. 10.(목)"), (True, "2026. 6. 10.(수)"))
        self.assertEqual(self.conv("6/10(수요일)"), (True, "2026. 6. 10.(수)"))

    def test_weekdays(self):
        self.assertEqual(self.conv("2026-3-24")[1], "2026. 3. 24.(화)")   # 관련 공문 날짜
        self.assertEqual(self.conv("2026-2-27")[1], "2026. 2. 27.(금)")
        self.assertEqual(self.conv("2027-1-3")[1], "2027. 1. 3.(일)")
        self.assertEqual(self.conv("2028-2-29")[1], "2028. 2. 29.(화)")   # 윤년

    def test_year_omitted_uses_this_year(self):
        self.assertEqual(self.conv("1/5")[1], "2026. 1. 5.(월)")

    def test_errors(self):
        self.assertIn("없는 날짜", self.conv("2/30")[1])
        self.assertIn("없는 날짜", self.conv("13/1")[1])
        self.assertFalse(self.conv("")[0])
        self.assertFalse(self.conv("내일")[0])
        self.assertFalse(self.conv("416690")[0])
        self.assertFalse(self.conv("6/10/2026")[0])


if __name__ == "__main__":
    unittest.main()


class MemoFactsTest(unittest.TestCase):
    """AI로 공문 쓰기 C단계: 메모 속 날짜·시각·교시·금액을 공문 형식으로"""
    T = date(2026, 5, 7)

    def f(self, memo, today=None):
        return c.memo_facts(memo, today or self.T)

    def test_real_memo(self):
        r = self.f("흡연예방교육 5/11 5교시 1,2,3학년 전원 관련 송파구보건소 건강증진과-6085 4/28")
        self.assertEqual(r["date_texts"], ["2026. 5. 11.(월)"])
        self.assertEqual(r["related"], ["2026. 4. 28."])      # 문서번호(-6085) 뒤 날짜는 관련 문서 시행일
        self.assertEqual(r["periods"], ["5교시"])
        self.assertEqual(r["times"], [])                   # 6085 같은 문서번호를 시각·금액으로 안 읽음
        self.assertEqual(r["money"], [])

    def test_periods_and_ranges(self):
        r = self.f("캠프 12월 21일~22일 14시 30분 출발, 기간 4/13~4/24, 15:30~16:20, 5~6교시")
        self.assertEqual(r["date_texts"], ["2026. 12. 21.(월) ~ 12. 22.(화)", "2026. 4. 13.(월) ~ 4. 24.(금)"])
        self.assertEqual(r["times"], ["14:30", "15:30", "16:20"])
        self.assertEqual(r["periods"], ["5~6교시"])

    def test_year_rollover_and_dash(self):
        r = self.f("2026-6-10 회의, 3-5학년, 12. 30.~1. 2. 캠프, 1시간 진행")
        self.assertEqual(r["date_texts"], ["2026. 6. 10.(수)", "2026. 12. 30.(수) ~ 2027. 1. 2.(토)"])
        self.assertEqual(r["times"], [])                   # '1시간' 은 시각 아님
        # 12월에 쓰는 '1월 5일' 은 내년
        self.assertEqual(self.f("1월 5일 개학", date(2026, 12, 9))["date_texts"], ["2027. 1. 5.(화)"])

    def test_money(self):
        r = self.f("버스 40700원, 간식 1,250,000원, 금 157900원")
        self.assertEqual(r["money"], ["금40,700원(금사만칠백원)", "금1,250,000원(금백이십오만원)",
                                      "금157,900원(금십오만칠천구백원)"])

    def test_nothing(self):
        r = self.f("학생 20517 홍길동, 0.5배, 거원중학교-2486(2026. 3. 9.)")
        self.assertEqual(r["related"], ["2026. 3. 9."])
        self.assertEqual(r["date_texts"] + r["money"] + r["times"] + r["periods"], [])

    def test_wrong_weekdays(self):
        self.assertEqual(c.wrong_weekdays("2026. 5. 11.(월) / 2026. 5. 12.(월)"), ["2026. 5. 12.(월) → (화)"])
        self.assertEqual(c.wrong_weekdays("2026. 2. 30.(월)"), ["2026. 2. 30.(월) → 없는 날짜"])


class RelatedDateTest(unittest.TestCase):
    def test_date_after_doc_number_is_related(self):
        r = c.memo_facts("제2차 교복선정위원회 결과, 관련 거원중학교-7717 6/29, 회의 7/1", date(2026, 7, 3))
        self.assertEqual(r["related"], ["2026. 6. 29."])
        self.assertEqual(r["date_texts"], ["2026. 7. 1.(수)"])
        self.assertEqual(c.memo_facts("관련 거원중학교-2486(3/9), 3/31 발송", date(2026, 3, 30))["related"],
                         ["2026. 3. 9."])


class KoreanMoneyTest(unittest.TestCase):
    def test_korean_units(self):
        f = lambda m: c.memo_facts(m, date(2026, 12, 9))["money"]
        self.assertEqual(f("협의회 비용은 10만원"), ["금100,000원(금십만원)"])
        self.assertEqual(f("간식 3만 5천원, 버스 15만 7900원"), ["금35,000원(금삼만오천원)", "금157,900원(금십오만칠천구백원)"])
        self.assertEqual(f("예산 1억 2천만 원"), ["금120,000,000원(금일억이천만원)"])
        self.assertEqual(f("강사비 5천원과 40700원"), ["금5,000원(금오천원)", "금40,700원(금사만칠백원)"])
        self.assertEqual(f("1,2,3학년 10명, 3천 명"), [])
