"""한결의 키와 글꼴 설정을 따라가는지 확인한다."""
import base64
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import samtheme
from settings import Settings


def enc(text):
    return "b64:" + base64.b64encode(text.encode()).decode()


class SharedKeys(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        p = mock.patch.object(samtheme, "ROOT", self.dir.name)
        p.start()
        self.addCleanup(p.stop)
        self.s = Settings.__new__(Settings)
        self.s.data = {"keys_enc": {}, "models": {}, "priority": "groq", "extra_provider": ""}

    def put(self, name, data):
        with open(os.path.join(self.dir.name, name), "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def used(self):
        return [(c["provider"], c["key"]) for c in self.s.active_configs()]

    def test_no_file(self):
        self.assertEqual(self.used(), [])

    def test_borrow_free_keys_only(self):
        self.put("keys.json", {"keys_enc": {"gemini": enc("G"), "groq": enc("Q"), "openai": enc("O"), "neis": enc("N")}})
        self.assertEqual(self.used(), [("groq", "Q"), ("gemini", "G")])

    def test_other_company_when_no_free_key(self):
        self.put("keys.json", {"keys_enc": {"openai": enc("O"), "neis": enc("N")}})
        self.assertEqual(self.used(), [("openai", "O")])

    def test_neis_key_is_never_used(self):
        self.put("keys.json", {"keys_enc": {"neis": enc("N")}})
        self.assertEqual(self.used(), [])

    def test_own_key_wins(self):
        self.put("keys.json", {"keys_enc": {"groq": enc("Q")}})
        self.s.data["keys_enc"] = {"gemini": enc("MINE")}
        self.assertEqual(self.used(), [("gemini", "MINE")])

    def test_not_copied_into_own_settings(self):
        self.put("keys.json", {"keys_enc": {"groq": enc("Q")}})
        self.s.active_configs()
        self.assertEqual(self.s.data["keys_enc"], {})
        self.assertEqual(self.s.get_key("groq"), "")

    def test_broken_files(self):
        for text in ("", "{", "[]", '{"keys_enc": 3}', '{"keys_enc": {"groq": 5}}'):
            self.put("keys.json", text)
            self.assertEqual(self.used(), [])

    def test_icon_outside_folder_is_ignored(self):
        with tempfile.TemporaryDirectory() as other:
            open(os.path.join(other, "pumui.ico"), "w").close()
            self.put("theme.json", {"iconFolder": other})
            self.assertEqual(samtheme.icon_path("pumui", "원래"), "원래")
        self.put("pumui.ico", "x")
        os.mkdir(os.path.join(self.dir.name, "Icons"))
        self.put(os.path.join("Icons", "pumui.ico"), "x")
        self.put("theme.json", {"iconFolder": os.path.join(self.dir.name, "Icons")})
        self.assertTrue(samtheme.icon_path("pumui", "원래").endswith("pumui.ico"))


if __name__ == "__main__":
    unittest.main()
