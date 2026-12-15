"""AI 연결 테스트 (인터넷 없이 실행).  실행: python -m unittest discover tests

진짜 AI 서버에는 보내지 않는다. 요청 함수(_call, list_models)를 가짜로 바꿔 재시도·넘기기 순서를 확인한다.
"""
import io
import json
import os
import tempfile
import unittest
from unittest import mock

import ai_client as client
import ai_text as text
import settings


class StripForeignTest(unittest.TestCase):
    def test_keeps_plain_korean(self):
        for s in ["1. 관련: 학교교육계획", "  가. 일시: 2026. 5. 11.(월) 5교시", "붙임  계획서 1부.  끝.", ""]:
            self.assertEqual(text.strip_foreign(s), s)

    def test_common_words_become_korean(self):
        self.assertEqual(text.strip_foreign("  가. 表示 내용"), "  가. 표시 내용")
        self.assertEqual(text.strip_foreign("흡연예방교육 實施 계획"), "흡연예방교육 실시 계획")

    def test_removes_japanese_and_keeps_indent(self):
        self.assertEqual(text.strip_foreign("  나. 장소に 시청각실"), "  나. 장소 시청각실")
        self.assertEqual(text.strip_foreign("  다. 대상 の 전교생"), "  다. 대상 전교생")
        self.assertEqual(text.strip_foreign("の가. 내용"), "가. 내용")
        self.assertEqual(text.strip_foreign("    1) 강사: 外部 강사"), "    1) 강사: 강사")

    def test_keeps_two_spaces_before_end(self):
        self.assertEqual(text.strip_foreign("붙임  計劃서 1부.  끝."), "붙임  계획서 1부.  끝.")

    def test_has_foreign(self):
        self.assertTrue(text.has_foreign("表示"))
        self.assertFalse(text.has_foreign("표시 ○○"))


class ParseJsonTest(unittest.TestCase):
    def test_plain_and_code_block_and_think(self):
        want = {"title": "제목", "lines": ["1. 관련: 학교교육계획"]}
        raw = json.dumps(want, ensure_ascii=False)
        self.assertEqual(text.parse_json(raw), want)
        self.assertEqual(text.parse_json("```json\n" + raw + "\n```"), want)
        self.assertEqual(text.parse_json("<think>생각 {중괄호}</think>\n" + raw), want)
        self.assertEqual(text.parse_json("여기 있어요:\n" + raw + "\n끝"), want)

    def test_bad(self):
        for bad in ["", "JSON 없음", "{망가짐", "[1, 2]"]:
            with self.assertRaises(text.ParseError):
                text.parse_json(bad)


class DetectAndPickTest(unittest.TestCase):
    def test_detect(self):
        self.assertEqual(client.detect_provider("AQ.Ab12cd"), "gemini")
        self.assertEqual(client.detect_provider(" AIzaSyXX "), "gemini")
        self.assertEqual(client.detect_provider("gsk_abc"), "groq")
        self.assertEqual(client.detect_provider("sk-ant-x"), "anthropic")
        self.assertEqual(client.detect_provider("sk-or-x"), "openrouter")
        self.assertEqual(client.detect_provider("sk-proj-x"), "openai")
        self.assertEqual(client.detect_provider("abcdef"), "")

    def test_pick_gemini(self):
        # 2026-12-09 실제 목록 일부
        names = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.5-flash", "gemini-3.5-flash-lite",
                 "gemini-3.5-transcribe", "gemini-3.7-flash", "gemini-3.8-flash", "gemini-3.8-flash-tts",
                 "gemini-3-flash-preview", "gemini-flash-latest", "gemini-flash-lite-latest", "gemini-omni-1.2-flash",
                 "gemini-3.1-flash-image", "gemma-4-31b-it", "gemini-pro-latest"]
        p = client.pick_text_models("gemini", [(n, None) for n in names])
        self.assertEqual(p["model"], "gemini-flash-latest")
        self.assertEqual(p["fallbacks"], ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.5-flash-lite"])
        self.assertEqual(p["vision"], [])

    def test_pick_groq(self):
        # 2026-12-09 실제 목록: 사진은 qwen 만 읽음, 글은 gpt-oss-120b 가 먼저
        names = ["allam-2-7b", "canopylabs/orpheus-v1-english", "meta-llama/llama-prompt-guard-2-86m",
                 "openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-safeguard-20b", "qwen/qwen3.8-27b",
                 "whisper-large-v3"]
        p = client.pick_text_models("groq", [(n, None) for n in names])
        self.assertEqual(p["model"], "openai/gpt-oss-120b")
        self.assertEqual(p["fallbacks"], ["qwen/qwen3.8-27b", "openai/gpt-oss-20b"])
        self.assertEqual(p["vision"], ["qwen/qwen3.8-27b"])

    def test_pick_groq_nothing(self):
        with self.assertRaises(client.AIError):
            client.pick_text_models("groq", [("whisper-large-v3", None)])

    def test_one_list_gives_photo_and_text_models(self):
        """[연결 확인] 한 번으로 품의용(사진)과 공문용(글) 모델을 함께 고른다."""
        names = [("openai/gpt-oss-120b", None), ("qwen/qwen3.8-27b", None)]
        with mock.patch.object(client, "list_models", return_value=names):
            provider, p = client.test_connection("gsk_x")
        self.assertEqual((provider, p["model"], p["text"]["model"]),
                         ("groq", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"))

    def test_models_for(self):
        cfg = {"model": "a", "fallbacks": ["b", "a", ""], "vision": ["v"]}
        self.assertEqual(client.models_for(cfg, False), ["a", "b"])
        self.assertEqual(client.models_for(cfg, True), ["v"])
        self.assertEqual(client.models_for({"model": "a", "fallbacks": [], "vision": []}, True), ["a"])


class FriendlyErrorTest(unittest.TestCase):
    def test_messages(self):
        self.assertIn("키가 올바르지 않아요", client.friendly_http_error(401))
        self.assertIn("키가 올바르지 않아요", client.friendly_http_error(400, '{"reason": "API_KEY_INVALID"}'))
        self.assertIn("한도", client.friendly_http_error(429))
        self.assertIn("바빠요", client.friendly_http_error(503))

    def test_mask(self):
        k = "gsk_" + "A" * 40
        self.assertNotIn(k, client.mask(f"bad key {k} here"))
        g = "AQ." + "b" * 40
        self.assertNotIn(g, client.mask("x " + g))
        self.assertNotIn("mysecretkey123", client.mask("오류 mysecretkey123", ["mysecretkey123"]))


def _cfg(p, model="m1", fallbacks=("m2",), vision=()):
    return {"provider": p, "key": "k-" + p, "model": model, "fallbacks": list(fallbacks), "vision": list(vision)}


class AskTest(unittest.TestCase):
    """재시도·다른 모델·다른 회사로 넘기기 순서 (가짜 요청)."""

    def setUp(self):
        self.calls = []
        self.sleep = mock.patch.object(client.time, "sleep").start()
        self.addCleanup(mock.patch.stopall)

    def fake(self, plan):
        """plan: {(회사, 모델): [결과 또는 오류번호, ...]} 차례로 돌려줌"""
        def call(provider, key, model, prompt, images=(), **kw):
            self.calls.append((provider, model))
            seq = plan.get((provider, model), [404])
            r = seq.pop(0) if len(seq) > 1 else seq[0]
            if isinstance(r, int):
                raise client.AIError(f"오류 {r}", r)
            return r
        mock.patch.object(client, "_call", side_effect=call).start()

    def test_first_ok(self):
        self.fake({("groq", "m1"): ['{"title": "t"}']})
        out = client.ask([_cfg("groq"), _cfg("gemini")], "p")
        self.assertEqual(out["provider"], "groq")
        self.assertEqual(out["data"], {"title": "t"})
        self.assertEqual(self.calls, [("groq", "m1")])

    def test_busy_retry_once_then_next_model(self):
        self.fake({("groq", "m1"): [503, 503], ("groq", "m2"): ['{"a": 1}']})
        out = client.ask([_cfg("groq")], "p")
        self.assertEqual(self.calls, [("groq", "m1"), ("groq", "m1"), ("groq", "m2")])
        self.assertEqual(out["model"], "m2")
        self.sleep.assert_called_once_with(2)

    def test_busy_retry_only_once_per_provider(self):
        # 2026-12-09 실제: Gemini 가 모델마다 503 → 모델마다 다시 하면 21초. 다시 하기는 1번만
        self.fake({("gemini", "m1"): [503], ("gemini", "m2"): [503], ("gemini", "m3"): ['{"a": 1}']})
        client.ask([_cfg("gemini", "m1", ["m2", "m3"])], "p")
        self.assertEqual(self.calls, [("gemini", "m1"), ("gemini", "m1"), ("gemini", "m2"), ("gemini", "m3")])

    def test_rate_limit_goes_to_next_provider(self):
        self.fake({("groq", "m1"): [429], ("groq", "m2"): [429], ("gemini", "m1"): ['{"a": 1}']})
        out = client.ask([_cfg("groq"), _cfg("gemini")], "p")
        self.assertEqual(out["provider"], "gemini")

    def test_bad_key_skips_other_models(self):
        self.fake({("groq", "m1"): [401], ("gemini", "m1"): ['{"a": 1}']})
        out = client.ask([_cfg("groq"), _cfg("gemini")], "p")
        self.assertEqual(self.calls, [("groq", "m1"), ("gemini", "m1")])
        self.assertEqual(out["provider"], "gemini")

    def test_404_refreshes_models(self):
        self.fake({("groq", "old"): [404], ("groq", "old2"): [404], ("groq", "new"): ['{"a": 1}']})
        picked = {"model": "new", "fallbacks": [], "vision": []}
        with mock.patch.object(client, "text_models", return_value=picked) as tc:
            out = client.ask([_cfg("groq", "old", ["old2"])], "p")
        tc.assert_called_once_with("k-groq", "groq")
        self.assertEqual(out["model"], "new")
        self.assertEqual(out["new_models"], {"groq": picked})

    def test_no_model_yet_picks_one(self):
        """예전 설정에는 글 쓰는 모델이 없다 → 처음 한 번 골라서 쓰고, 저장하게 돌려준다."""
        self.fake({("groq", "new"): ['{"a": 1}']})
        picked = {"model": "new", "fallbacks": [], "vision": []}
        with mock.patch.object(client, "text_models", return_value=picked):
            out = client.ask([_cfg("groq", "", [])], "p")
        self.assertEqual((out["model"], out["new_models"]), ("new", {"groq": picked}))

    def test_check_rejects_answer(self):
        self.fake({("groq", "m1"): ['{"body": "금40,000원"}'], ("groq", "m2"): ['{"body": "금40,000원"}'],
                   ("gemini", "m1"): ['{"body": "금40,700원"}']})

        def check(data):
            if "금40,700원" not in data["body"]:
                raise client.AIError("금액이 바뀜", 422)
        out = client.ask([_cfg("groq"), _cfg("gemini")], "p", check=check)
        self.assertEqual(out["provider"], "gemini")

    def test_bad_json_goes_next(self):
        self.fake({("groq", "m1"): ["답 없음"], ("groq", "m2"): ['{"ok": true}']})
        self.assertEqual(client.ask([_cfg("groq")], "p")["model"], "m2")

    def test_all_fail_message(self):
        self.fake({("groq", "m1"): [429], ("groq", "m2"): [429], ("gemini", "m1"): [503], ("gemini", "m2"): [503]})
        with self.assertRaises(client.AIError) as cm:
            client.ask([_cfg("groq"), _cfg("gemini")], "p")
        self.assertIn("모두 실패", str(cm.exception))

    def test_images_use_vision_models_and_limit(self):
        self.fake({("groq", "v1"): ['{"a": 1}']})
        img = [("image/jpeg", b"x")]
        out = client.ask([_cfg("groq", vision=["v1"])], "p", images=img)
        self.assertEqual(out["model"], "v1")
        with self.assertRaises(client.AIError):
            client.ask([_cfg("groq", vision=["v1"])], "p", images=img * 4)

    def test_no_configs(self):
        with self.assertRaises(client.AIError):
            client.ask([], "p")


class KeyProblemTest(unittest.TestCase):
    def test_gemini_bad_key_is_key_problem(self):
        """Gemini 는 틀린 키에 401 이 아니라 400 을 준다 → 다른 모델로 헛되이 다시 하지 않게 401 로 본다."""
        err = client.urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b'{"reason": "API_KEY_INVALID"}'))
        with mock.patch.object(client.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(client.AIError) as cm:
                client._request("https://example.invalid", "gemini", "AQ.x", {})
        self.assertEqual(cm.exception.code, 401)


class SettingsTest(unittest.TestCase):
    """키 하나로 품의·공문을 함께 쓰는지 (임시 폴더의 설정 파일로)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "settings.json")
        p = mock.patch.object(settings, "config_path", return_value=self.path)
        p.start()
        self.addCleanup(p.stop)

    def _saved(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return settings.Settings()

    @unittest.skipUnless(os.name == "nt", "윈도우에서만")
    def test_key_is_encrypted_in_file(self):
        s = settings.Settings()
        s.set_key("groq", "  gsk_secret123  ")
        s.save()
        with open(self.path, encoding="utf-8") as f:
            raw = f.read()
        self.assertIn("dpapi:", raw)
        self.assertNotIn("gsk_secret123", raw)
        self.assertEqual(settings.Settings().get_key("groq"), "gsk_secret123")

    def test_old_settings_work_for_gongmun(self):
        s = self._saved({"keys_enc": {"groq": settings.encrypt_key("gsk_a"), "gemini": settings.encrypt_key("AQ.b")},
                         "models": {"groq": {"model": "qwen", "fallbacks": ["scout"]}}, "priority": "groq"})
        self.assertEqual([c["provider"] for c in s.text_configs()], ["groq", "gemini"])
        self.assertEqual(s.text_configs()[0], {"provider": "groq", "key": "gsk_a", "model": "", "fallbacks": [],
                                               "vision": ["qwen", "scout"]})

    def test_text_model_does_not_touch_pumui_model(self):
        s = self._saved({"keys_enc": {"groq": settings.encrypt_key("gsk_a")},
                         "models": {"groq": {"model": "qwen", "fallbacks": ["scout"]}}})
        s.set_text_model("groq", {"model": "gpt-oss", "fallbacks": ["llama"], "vision": ["x"]})
        self.assertEqual((s.active_configs()[0]["model"], s.active_configs()[0]["fallbacks"]), ("qwen", ["scout"]))
        self.assertEqual((s.text_configs()[0]["model"], s.text_configs()[0]["fallbacks"]), ("gpt-oss", ["llama"]))
        s.set_model("groq", "qwen2", ["y"])           # 품의 모델을 바꿔도 공문 모델은 그대로
        self.assertEqual(s.text_configs()[0]["model"], "gpt-oss")

    def _hangul(self, text):
        path = os.path.join(os.path.dirname(self.path), "hangul.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        p = mock.patch.object(settings, "hangul_settings_path", return_value=path)
        p.start()
        self.addCleanup(p.stop)

    def test_import_from_hangul_once_without_keys(self):
        mine = settings.encrypt_key("gsk_mine")
        s = self._saved({"keys_enc": {"groq": mine}})
        self._hangul(json.dumps({"ai": {"keys_enc": {"groq": "dpapi:x", "gemini": "dpapi:y"}, "priority": "gemini"},
                                 "money_il_before_cheon": False, "ai_writer": {"template": "② 실시·개최"}}))
        s.import_from_hangul()
        s = settings.Settings()                       # 저장된 것을 다시 읽음
        self.assertEqual(s["ai_template"], "② 실시·개최")
        self.assertEqual((s["keys_enc"], s["priority"]), ({"groq": mine}, "groq"))
        s["ai_template"] = ""
        s.import_from_hangul()                        # 두 번째부터는 가져오지 않음
        self.assertEqual(s["ai_template"], "")

    def test_import_keeps_my_choice(self):
        s = self._saved({"ai_template": "① 붙임 보고"})
        self._hangul(json.dumps({"ai_writer": {"template": "② 실시·개최"}}))
        s.import_from_hangul()
        self.assertEqual(s["ai_template"], "① 붙임 보고")

    def test_import_broken_file_is_quiet(self):
        for text in ("{망가짐", "[]", "{}", '{"ai_writer": null}', '{"ai_writer": {"template": 3}}'):
            with self.subTest(text=text):
                self._hangul(text)
                s = settings.Settings()
                s["hangul_checked"] = False
                s.import_from_hangul()
                self.assertEqual((s["ai_template"], s["hangul_checked"]), ("", True))


if __name__ == "__main__":
    unittest.main()
