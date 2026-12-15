"""공문 틀 테스트 (한글 없이 실행)."""
import datetime
import json
import os
import tempfile
import unittest

import gongmun as gm


class GongmunTest(unittest.TestCase):
    def write(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
        self.addCleanup(os.remove, path)
        return path

    def test_real_file(self):
        tpls, problems = gm.load()
        self.assertEqual(problems, [])
        self.assertEqual(len(tpls), 8)
        for t in tpls:
            text = "\n".join(t.lines)
            self.assertIn("끝.", text, t.name)          # 모든 틀은 '끝.'으로 끝남
            for line in t.lines:                         # 들여쓰기는 2칸 단위
                lead = len(line) - len(line.lstrip(" "))
                if not line.startswith(" " * 6):         # 붙임 둘째 줄(6칸)은 예외
                    self.assertEqual(lead % 2, 0, f"{t.name}: {line!r}")

    def test_fill_year(self):
        t = gm.Template("x", ["1. 관련: ○({올해}. ○. ○.)", "  가. {올해}학년도"])
        lines = gm.fill(t, datetime.date(2027, 3, 2))
        self.assertEqual(lines, ["1. 관련: ○(2027. ○. ○.)", "  가. 2027학년도"])
        self.assertEqual(gm.to_text(lines), "1. 관련: ○(2027. ○. ○.)\r\n  가. 2027학년도")

    def test_attach_rows(self):
        """붙임이 여러 개면 1. 2. 3. 으로 쓰고, 둘째 줄부터 첫 줄의 번호 자리에 맞춘다."""
        lines = gm.align_attach(["  가. x", "붙임  1. a 1부.", "      2. b 1부.", "      3. c 1부.  끝."])
        self.assertEqual(lines, ["  가. x", "붙임  1. a 1부.", "\u3000\u3000  2. b 1부.", "\u3000\u3000  3. c 1부.  끝."])
        for t in gm.load()[0]:
            filled = gm.fill(t)
            start = next((i for i, l in enumerate(filled) if l.startswith("붙임")), len(filled))
            rows = filled[start:]
            if len(rows) > 1:
                for n, row in enumerate(rows, 1):
                    head = "붙임  " if n == 1 else "\u3000\u3000  "
                    self.assertTrue(row.startswith(f"{head}{n}. "), f"{t.name}: {row!r}")

    def test_school_year(self):
        """학년도는 3월 1일 시작: 1~2월은 지난해."""
        D = datetime.date
        self.assertEqual(gm.school_year(D(2027, 2, 28)), 2026)
        self.assertEqual(gm.school_year(D(2027, 1, 2)), 2026)
        self.assertEqual(gm.school_year(D(2027, 3, 1)), 2027)
        self.assertEqual(gm.school_year(D(2026, 12, 31)), 2026)
        self.assertEqual(gm.fill_years("{학년도}학년도 ({올해}. 2. 5.)", D(2027, 2, 5)), "2026학년도 (2027. 2. 5.)")

    def test_real_file_uses_school_year_for_hakneondo(self):
        """'학년도' 앞에는 {올해} 가 아니라 {학년도} 를 써야 1~2월에 안 틀린다."""
        tpls, _ = gm.load()
        for t in tpls:
            for line in t.lines:
                self.assertNotIn("{올해}학년도", line, t.name)

    def test_html_keeps_spaces(self):
        h = gm.to_html(["1. 관련", "  가. a<b", "", "붙임  ○ 1부.  끝."])
        self.assertIn("<p>1. 관련</p>", h)
        self.assertIn("<p>&nbsp;&nbsp;가. a&lt;b</p>", h)
        self.assertIn("<p><br></p>", h)
        self.assertIn("<p>붙임&nbsp; ○ 1부.&nbsp; 끝.</p>", h)

    def test_bad_entries_skipped(self):
        path = self.write({"틀": [{"이름": "좋음", "본문": ["1. 가  끝."]},
                                  {"이름": "", "본문": ["x"]},
                                  {"이름": "빈것", "본문": ["", " "]},
                                  {"이름": "숫자", "본문": [1, 2]}]})
        tpls, problems = gm.load(path)
        self.assertEqual([t.name for t in tpls], ["좋음"])
        self.assertEqual(len(problems), 3)

    def test_missing_and_broken_file(self):
        self.assertEqual(gm.load("없는파일.json")[0], [])
        tpls, problems = gm.load(self.write("{깨짐"))
        self.assertEqual(tpls, [])
        self.assertTrue(problems)

    def test_wrong_shapes_never_crash(self):
        """메모장으로 잘못 고쳐도 멈추지 않고 문제로 알려 준다 (한글 도우미 test_broken_files 에서 옮김)."""
        for data in ([1, 2], "안녕", {"틀": "x"}, {"틀": 5}, {"틀": ["x"]}):
            with self.subTest(data=data):
                tpls, problems = gm.load(self.write(json.dumps(data, ensure_ascii=False)))
                self.assertEqual(tpls, [])
                self.assertTrue(problems)


if __name__ == "__main__":
    unittest.main()
