"""공문 본문 점검 테스트 (공문틀_분석.md '실제 문서에서 발견한 실수').  실행: python -m unittest discover tests"""
import unittest

import gongmun_check as g

GOOD = ["1. 관련: 송파구보건소 건강증진과-6085(2026. 4. 28.)",
        "2. 흡연 예방 교육을 아래와 같이 실시하고자 합니다.",
        "  가. 일시: 2026. 5. 11.(월) 5교시",
        "  나. 대상: 1, 2, 3학년 전원",
        "    1) 강사: ○○○",
        "    2) 방식: 시청각 교육",
        "  다. 내용: 흡연 예방",
        "",
        "붙임  1. 조회 회신서 1부.",
        "      2. 흡연예방서약서 1부.",
        "      3. 결과보고서 1부.  끝."]


class NumberingTest(unittest.TestCase):
    def test_good(self):
        self.assertEqual(g.check(GOOD), [])

    def test_duplicate_skip_typo(self):
        self.assertIn("번호 중복", g.check_numbering(["1. a", "  가. a", "  나. b", "  나. c"])[0])
        self.assertIn("건너뜀", g.check_numbering(["1. a", "  가. a", "  나. b", "  다. c", "  마. d"])[0])
        self.assertIn("오타", g.check_numbering(["1. a", "  가. a", "  나. b", "  대. c"])[0])
        self.assertIn("시작하지 않아요", g.check_numbering(["1. a", "  나. a"])[0])

    def test_child_restarts(self):
        self.assertEqual(g.check_numbering(["1. a", "  가. x", "2. b", "  가. y", "  나. z"]), [])

    def test_attach_numbers(self):
        # 사용자 규칙(2026-12-15): 붙임은 언제나 1. 2. 3.
        self.assertEqual(g.check_numbering(["붙임  가. a 1부.", "      나. b 1부.  끝."]),
                         ["붙임 번호는 1. 2. 3.으로 써요"])
        self.assertEqual(g.check_numbering(["붙임  1. a 1부.", "\u3000\u3000  2. b 1부.  끝."]), [])
        self.assertTrue(g.check_numbering(["붙임  1. a 1부.", "      3. b 1부.  끝."]))


class FormatTest(unittest.TestCase):
    def test_money_date_end(self):
        p = g.check_formats(["가. 금액: 금40.700원", "나. 날짜: 2026.4.30.", "다. 2026. 5. 12.(월)", "붙임  a 1부. 끝."])
        self.assertTrue(any("마침표" in x for x in p))
        self.assertTrue(any("띄어쓰기" in x for x in p))
        self.assertTrue(any("요일" in x for x in p))
        self.assertTrue(any("끝." in x for x in p))


class FixTest(unittest.TestCase):
    def test_particles(self):
        self.assertEqual(g.fix_particles("2. 흡연예방교육을(를) 아래와"), "2. 흡연예방교육을 아래와")
        self.assertEqual(g.fix_particles("2. 리더십캠프을(를) 아래와"), "2. 리더십캠프를 아래와")
        self.assertEqual(g.fix_particles("2. 흡연예방교육 를 아래와"), "2. 흡연예방교육을 아래와")
        self.assertEqual(g.fix_particles("2. 캠프을 아래와 같이"), "2. 캠프를 아래와 같이")
        self.assertEqual(g.fix_particles("위원회와(과) 협의"), "위원회와 협의")
        self.assertEqual(g.fix_particles("[학생생활규정 개정(안)]을(를) 붙임과"), "[학생생활규정 개정(안)]을 붙임과")
        self.assertEqual(g.fix_particles("교육을 아래와"), "교육을 아래와")

    def test_blank_before_attach(self):
        self.assertEqual(g.fix_text(["2. a", "붙임  b 1부.  끝."]), ["2. a", "", "붙임  b 1부.  끝."])
        self.assertEqual(g.fix_text(["2. a", "", "", "붙임  b 1부.  끝."]), ["2. a", "", "붙임  b 1부.  끝."])


if __name__ == "__main__":
    unittest.main()
