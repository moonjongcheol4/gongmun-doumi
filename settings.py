"""설정 저장/불러오기.

설정 파일 위치: %APPDATA%\\품의도우미\\settings.json
API 키는 윈도우 DPAPI(현재 윈도우 사용자만 풀 수 있는 암호화)로 감싸서 저장한다.
"""
import base64
import json
import os
import sys

import samtheme

APP_NAME = "품의도우미"

DEFAULTS = {
    "api_key_enc": "",          # 암호화된 API 키
    "provider": "",             # gemini / anthropic / openai (실제로 쓰는 회사)
    "provider_choice": "auto",  # auto: 키 모양으로 자동 판별 / 아니면 직접 고른 회사
    "model": "",                # 비워 두면 연결 확인 때 자동 선택
    "fallback_models": None,    # 주 모델이 바쁠 때 대신 쓸 모델 목록
    "keys_enc": {},             # 회사별 암호화된 키 {"gemini": "...", "groq": "...", ...}
    "models": {},               # 회사별 {"model": 사진 읽는 모델, "fallbacks": [대신 쓸 모델],
                                #         "text": {"model": 글 쓰는 모델, "fallbacks": [...]}}
    "extra_provider": "",       # 세 번째 칸(기타 회사)에 고른 회사
    "priority": "groq",         # 먼저 쓸 AI: groq(빠름) / gemini(정확)
    "shipping_mode": "after",   # after: 해당 업체 품목 바로 다음 줄 / bottom: 맨 아래 한 줄 / exclude: 빼기
    "shipping_unit": "식",
    "name_mode": "short",       # short: 짧게 정리 / original: 쇼핑몰 상품명 그대로
    "count_word": "종",         # "외 ○종" 또는 "외 ○건"
    "default_related": "학교교육계획",
    "default_purpose": "",
    "attach_text": "지출(지급)품의서 1부.",
    "save_dir": "",             # 비워 두면 바탕화면
    "open_folder_after_save": True,
    "privacy_notice_seen": False,
    "ai_template": "",          # [공문(AI)]에서 마지막에 고른 틀 이름
    "hangul_checked": False,    # 한글 도우미 설정을 가져와 봤는지 (처음 켤 때 한 번만)
    "last_tab": "ai",           # 마지막에 본 탭: ai / pumui / gongmun
}


def _config_dir():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def config_path():
    return os.path.join(_config_dir(), "settings.json")


def hangul_settings_path():
    """공문 쓰기가 원래 들어 있던 '한글 도우미'의 설정 파일"""
    return os.path.join(os.environ.get("APPDATA") or "", "한글도우미", "settings.json")


# ---------------- 윈도우 DPAPI ----------------
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out))
    if not ok:
        raise OSError("DPAPI 처리 실패")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def encrypt_key(key: str) -> str:
    if not key:
        return ""
    raw = key.encode("utf-8")
    if sys.platform == "win32":
        try:
            return "dpapi:" + base64.b64encode(_dpapi(raw, True)).decode()
        except Exception:
            pass
    return "b64:" + base64.b64encode(raw).decode()


def decrypt_key(enc: str) -> str:
    if not enc:
        return ""
    try:
        kind, payload = enc.split(":", 1)
        raw = base64.b64decode(payload)
        if kind == "dpapi":
            raw = _dpapi(raw, False)
        return raw.decode("utf-8")
    except Exception:
        return ""


class Settings:
    def __init__(self):
        self.data = dict(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(config_path(), encoding="utf-8") as f:
                saved = json.load(f)
            for k in DEFAULTS:
                if k in saved:
                    self.data[k] = saved[k]
            self._migrate()
        except FileNotFoundError:
            pass
        except Exception:
            pass

    def save(self):
        with open(config_path(), "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    def __getitem__(self, k):
        return self.data.get(k, DEFAULTS.get(k))

    def __setitem__(self, k, v):
        self.data[k] = v

    def import_from_hangul(self):
        """처음 켤 때 한 번, 한글 도우미의 [AI로 쓰기]에서 마지막에 고른 틀을 이어받는다.

        API 키는 가져오지 않는다 (이 프로그램에 넣은 키가 원본).
        금액 표기 설정(money_il_before_cheon)도 가져오지 않는다. 품의·공문 모두 '일천'으로 정했다."""
        if self["hangul_checked"]:
            return
        self["hangul_checked"] = True
        try:
            with open(hangul_settings_path(), encoding="utf-8-sig") as f:
                name = json.load(f)["ai_writer"]["template"]
            if isinstance(name, str) and not self["ai_template"]:
                self["ai_template"] = name
        except (OSError, ValueError, KeyError, TypeError):
            pass   # 한글 도우미를 쓰지 않았거나 읽을 수 없으면 그냥 넘어간다
        try:
            self.save()
        except OSError:
            pass

    def _migrate(self):
        """예전 버전(키 하나만 저장)의 설정을 회사별 저장 방식으로 옮긴다."""
        old = self.data.get("api_key_enc")
        if old and not self.data.get("keys_enc"):
            from ai_client import detect_provider
            p = self.data.get("provider") or detect_provider(decrypt_key(old))
            if p:
                self.data["keys_enc"] = {p: old}
                self.data["models"] = {p: {"model": self.data.get("model", ""),
                                           "fallbacks": self.data.get("fallback_models") or []}}
                if p not in ("gemini", "groq"):
                    self.data["extra_provider"] = p
        self.data["api_key_enc"] = ""

    def get_key(self, provider) -> str:
        return decrypt_key((self.data.get("keys_enc") or {}).get(provider, ""))

    def set_key(self, provider, value):
        keys = dict(self.data.get("keys_enc") or {})
        value = (value or "").strip()
        if value:
            keys[provider] = encrypt_key(value)
        else:
            keys.pop(provider, None)
        self.data["keys_enc"] = keys

    def get_model(self, provider):
        return dict((self.data.get("models") or {}).get(provider) or {})

    def set_model(self, provider, model, fallbacks=None):
        models = dict(self.data.get("models") or {})
        cur = dict(models.get(provider) or {})
        cur["model"] = model
        if fallbacks is not None:
            cur["fallbacks"] = fallbacks
        models[provider] = cur
        self.data["models"] = models

    def shared_keys(self):
        """한결의 [설정]에 저장된 AI 키 {회사: 키}. 이 프로그램에 키가 하나도 없을 때만 빌려 쓰고, 따로 저장하지 않는다.
        무료로 쓸 수 있는 groq·gemini 를 쓰고, 둘 다 없을 때만 다른 회사 키를 쓴다."""
        if any(self.get_key(p) for p in (self.data.get("keys_enc") or {})):
            return {}
        saved = samtheme.read_json("keys.json").get("keys_enc")
        saved = saved if isinstance(saved, dict) else {}
        for group in (("groq", "gemini"), ("mistral", "openrouter", "anthropic", "openai")):
            keys = {p: decrypt_key(saved[p]) for p in group if isinstance(saved.get(p), str)}
            keys = {p: k for p, k in keys.items() if k}
            if keys:
                return keys
        return {}

    def shared_providers(self):
        return set(self.shared_keys())

    def active_configs(self):
        """키가 들어 있는 회사들 (Gemini → Groq → 기타 순서). 여기에 키가 없으면 한결의 키."""
        shared = self.shared_keys()
        order = ["groq", "gemini"] if self.data.get("priority", "groq") == "groq" else ["gemini", "groq"]
        extra = self.data.get("extra_provider")
        if extra and extra not in order:
            order.append(extra)
        order += [p for p in shared if p not in order]
        out = []
        for p in order:
            key = self.get_key(p) or shared.get(p, "")
            if key:
                m = self.get_model(p)
                out.append({"provider": p, "key": key, "model": m.get("model", ""),
                            "fallbacks": m.get("fallbacks") or []})
        return out

    def set_text_model(self, provider, picked):
        """공문 쓰기용 모델 저장 (picked: ai_client.pick_text_models 결과)"""
        models = dict(self.data.get("models") or {})
        models[provider] = dict(models.get(provider) or {},
                                text={"model": picked["model"], "fallbacks": list(picked.get("fallbacks") or [])})
        self.data["models"] = models

    def text_configs(self):
        """공문 쓰기(ai_client.ask)용: 글은 글 쓰는 모델로, 사진이 있으면 사진 읽는 모델(품의와 같은 것)로.
        글 쓰는 모델이 아직 없으면(예전 설정) 비워 두고, ask 가 처음 한 번 골라 준다."""
        out = []
        for c in self.active_configs():
            text = self.get_model(c["provider"]).get("text") or {}
            out.append({"provider": c["provider"], "key": c["key"], "model": text.get("model", ""),
                        "fallbacks": text.get("fallbacks") or [],
                        "vision": [m for m in [c["model"]] + c["fallbacks"] if m]})
        return out

    @property
    def api_key(self) -> str:
        return decrypt_key(self.data.get("api_key_enc", ""))

    @api_key.setter
    def api_key(self, value: str):
        self.data["api_key_enc"] = encrypt_key(value.strip())

    def save_dir(self) -> str:
        d = self.data.get("save_dir") or ""
        if d and os.path.isdir(d):
            return d
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        return desktop if os.path.isdir(desktop) else os.path.expanduser("~")
