"""AI 공문 쓰기 지시문·답 정리 테스트 (인터넷 없이).  실행: python -m unittest discover tests"""
import datetime
import unittest

import ai_writer as writer
import privacy
from ai_client import AIError
from gongmun import Template

TPL = Template("② 실시·개최", ["1. 관련: ○○○○-○○○○({올해}. ○. ○.)",
                                "2. ○○○○을(를) 아래와 같이 실시하고자 합니다.",
                                "  가. 일시: {올해}. ○. ○.(○)", "", "붙임  ○○○○ 1부.  끝."])


class PromptTest(unittest.TestCase):
    def test_contains_template_memo_today(self):
        p = writer.build_prompt(TPL, " 흡연예방교육 5/11 ", today=datetime.date(2026, 12, 9))
        self.assertIn("2026. 12. 9.(수)", p)
        self.assertIn("2026학년도", p)
        self.assertIn("  가. 일시: 2026. ○. ○.(○)", p)       # {올해} 바뀜, 들여쓰기 그대로
        self.assertIn("흡연예방교육 5/11", p)
        self.assertNotIn("{올해}", p)
        self.assertNotIn("[사진]", p)

    def test_school_year_in_january(self):
        p = writer.build_prompt(TPL, "x", today=datetime.date(2027, 1, 10))
        self.assertIn("2026학년도", p)

    def test_photo_only(self):
        p = writer.build_prompt(TPL, "", image_count=2)
        self.assertIn(writer.NO_MEMO, p)
        self.assertIn("사진 2장", p)


class TidyTest(unittest.TestCase):
    def test_basic(self):
        r = writer.tidy({"title": "흡연예방교육 實施 계획",
                         "lines": ["", "1. 관련: 학교교육계획", "  가. 일시: 2026. 5. 11.(월)", "  나. 장소: ○○○",
                                   "", "붙임  계획서 1부.  끝.", ""],
                         "unsure": ["문서번호가 흐림"]}, image_count=1)
        self.assertEqual(r["title"], "흡연예방교육 실시 계획")
        self.assertEqual(r["lines"][0], "1. 관련: 학교교육계획")
        self.assertEqual(r["lines"][-1], "붙임  계획서 1부.  끝.")
        self.assertEqual(r["lines"][1], "  가. 일시: 2026. 5. 11.(월)")
        self.assertEqual(r["notes"][0], "○○ 1곳을 채워 주세요")
        self.assertIn("문서번호가 흐림", r["notes"])
        self.assertTrue(any("원본과 꼭 비교" in n for n in r["notes"]))

    def test_adds_end_and_string_lines(self):
        r = writer.tidy({"title": "t", "lines": "1. 관련: 학교교육계획\\n\\n붙임  계획서 1부."})
        self.assertEqual(r["lines"], ["1. 관련: 학교교육계획", "", "붙임  계획서 1부.  끝."])
        self.assertEqual(r["notes"], [])

    def test_check_answer(self):
        writer.check_answer({"lines": ["1. 관련"]})
        for bad in ({}, {"lines": []}, {"lines": ["", " "]}, {"lines": 3}):
            with self.assertRaises(AIError):
                writer.check_answer(bad)


class FactsCheckTest(unittest.TestCase):
    T = datetime.date(2026, 5, 7)

    def test_prompt_has_facts(self):
        p, facts = writer.prepare(TPL, "흡연예방교육 5/11 5교시, 강사비 150000원", today=self.T)
        self.assertIn("2026. 5. 11.(월) / 5교시 / 금150,000원(금십오만원)", p)
        self.assertEqual(writer.prepare(TPL, "날짜 없는 메모", today=self.T)[0].count("한 글자도 바꾸지"), 0)

    def test_check_rejects_changed(self):
        _, facts = writer.prepare(TPL, "5/11 5교시 14시 30분, 40700원, 관련 6085(4/28)", today=self.T)
        good = {"lines": ["1. 관련: 송파구보건소 건강증진과-6085(2026. 4. 28.)",
                          "  가. 일시: 2026. 5. 11.(월) 5교시 14:30", "  나. 금액: 금40,700원(금사만칠백원)"]}
        writer.make_check(facts)(good)
        for old, new in [("5. 11.", "5. 12."), ("5교시", "6교시"), ("14:30", "14:00"),
                         ("금40,700원", "금40,000원"), ("2026. 4. 28.", "2025. 4. 28.")]:
            bad = {"lines": [l.replace(old, new) for l in good["lines"]]}
            with self.subTest(old=old), self.assertRaises(AIError) as cm:
                writer.make_check(facts)(bad)
            self.assertIn("날짜·금액을 바꿔", str(cm.exception))

    def test_shape_problems(self):
        _, facts = writer.prepare(TPL, "학교폭력전담기구 12.3. 비용 10만원", today=self.T)
        ok = ["1. 관련: ○○○○-○○○○(2026. ○. ○.)", "2. 학교폭력전담기구를 아래와 같이 개최하고자 합니다.",
              "  가. 일시: 2026. 12. 3.(목)", "  나. 금액: 금100,000원(금십만원)", "", "붙임  ○○○○ 1부.  끝."]
        self.assertEqual(writer.shape_problems(ok, facts), [])
        self.assertEqual(writer.shape_problems([ok[0], "2. ○○○○을(를) 아래와 같이 실시하고자 합니다."] + ok[2:], facts),
                         ["주제를 안 채움"])
        self.assertEqual(writer.shape_problems(ok[1:], facts), ["관련 줄을 지움"])
        self.assertEqual(writer.shape_problems(ok[:4] + ["사안번호: 거원중-2026-04"] + ok[4:], facts), ["번호 없는 줄"])
        with self.assertRaises(AIError):
            writer.make_check(facts)({"lines": ok[1:]})

    def test_tidy_fixes(self):
        r = writer.tidy({"title": "흡연예방교육을(를) 실시", "lines": [
            "1. 관련: 학교교육계획", "2. 흡연예방교육 를 아래와 같이 실시하고자 합니다.",
            "  가. 일시: 2026. 5. 12.(월) 5교시", "  나. 장소: 각 교실", "  나. 대상: 전교생", "붙임  계획서 1부. 끝."]})
        self.assertEqual(r["lines"], ["1. 관련: 학교교육계획", "2. 흡연예방교육을 아래와 같이 실시하고자 합니다.",
                                      "  가. 일시: 2026. 5. 12.(화) 5교시", "  나. 장소: 각 교실",
                                      "  나. 대상: 전교생", "", "붙임  계획서 1부.  끝."])
        self.assertEqual(r["title"], "흡연예방교육을 실시")
        self.assertTrue(any("번호 중복" in n for n in r["notes"]))


class AttachTest(unittest.TestCase):
    """사용자 규칙(2026-12-15): 붙임은 1. 2. 3., 둘째 줄부터 첫 줄 번호 자리에 맞춤, 하나면 번호 없음."""

    def tidy(self, *attach):
        r = writer.tidy({"title": "t", "lines": ["1. 관련: 학교교육계획", ""] + list(attach)})
        self.assertEqual(r["notes"], [])
        return r["lines"][2:]

    def test_letters_become_numbers_and_aligned(self):
        want = ["붙임  1. 제안서 1부.", "\u3000\u3000  2. 회의록 1부.", "\u3000\u3000  3. 명단 1부.  끝."]
        self.assertEqual(self.tidy("붙임  가. 제안서 1부.", "      나. 회의록 1부.", "      다. 명단 1부.  끝."), want)
        self.assertEqual(self.tidy("붙임 1. 제안서 1부.", "  2. 회의록 1부.", "        3. 명단 1부. 끝."), want)

    def test_single_has_no_number(self):
        self.assertEqual(self.tidy("붙임  1. 계획서 1부.  끝."), ["붙임  계획서 1부.  끝."])
        self.assertEqual(self.tidy("붙임  계획서 1부.  끝."), ["붙임  계획서 1부.  끝."])

    def test_prompt_never_allows_letters(self):
        p = writer.build_prompt(TPL, "x")
        self.assertIn("붙임 번호는 언제나 1. 2. 3.", p)
        self.assertNotIn("\u3000", p)


class PrivacyTest(unittest.TestCase):
    def test_found(self):
        for memo, label in [("홍길동(20517) 지도", "이름+학번"), ("20517 홍길동 상담", "이름+학번"),
                            ("학부모 010-1234-5678", "휴대전화"), ("연락 01012345678", "휴대전화"),
                            ("900101-1234567", "주민등록번호")]:
            with self.subTest(memo=memo):
                found = privacy.find(memo)
                self.assertTrue(found and found[0].startswith(label))
                for secret in ("20517", "5678", "1234567"):    # 알림에 개인정보를 다시 다 보여 주지 않음
                    self.assertNotIn(secret, found[0])

    def test_not_found(self):
        for memo in ["흡연예방교육 5/11 5교시 1,2,3학년 전원", "관련 거원중학교-11129(2026. 9. 1.) 결과",
                     "2026학년도 학생생활규정", "학교 02-405-4242", "전교생 520명, 금416,690원"]:
            with self.subTest(memo=memo):
                self.assertEqual(privacy.find(memo), [])


if __name__ == "__main__":
    unittest.main()
