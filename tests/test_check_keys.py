"""빌드 전 키 검사 테스트. 키 모양 글자는 이 파일이 검사에 걸리지 않게 나눠서 만든다."""
import os
import tempfile
import unittest

import check_keys


class CheckKeysTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    def put(self, name, text):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_finds_each_key_shape(self):
        for i, head in enumerate(("gsk" + "_", "AIza", "AQ" + ".", "sk" + "-ant-", "dpapi" + ":")):
            self.put(f"a{i}.txt", "메모 " + head + "a1" * 25)
        self.assertEqual(check_keys.find(self.root), [f"a{i}.txt" for i in range(5)])

    def test_settings_file_and_clean_files(self):
        self.put("sub/settings.json", "{}")
        self.put("ok.py", "key.startswith('gsk" + "_')")
        self.put("build/x.txt", "gsk" + "_" + "a1" * 25)
        self.assertEqual(check_keys.find(self.root), [os.path.join("sub", "settings.json")])

    def test_dist_warning(self):
        self.put("dist/A.exe", "")
        self.put("dist/메모.txt", "")
        self.assertEqual(check_keys.others_in_dist(self.root), ["메모.txt"])


if __name__ == "__main__":
    unittest.main()
