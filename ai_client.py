"""AI 회사 연결 (구글 Gemini / Groq / Mistral / OpenRouter / Claude / ChatGPT).

- 붙여넣은 API 키의 앞부분을 보고 어느 회사 키인지 자동으로 알아낸다.
- [연결 확인] 때 그 회사의 모델 목록을 받아 사진 읽기에 알맞은 모델을 자동으로 고른다.
- 요청은 모두 _call 하나로 보내고, 그 위에서 두 가지로 쓴다.
  · 품의: analyze_provider(장바구니 사진 → 품목, 여러 회사에 동시에), write_body(제목·개요)
  · 공문: ask(먼저 쓸 회사부터 차례로, 답을 검사해 안 맞으면 다음 모델·회사로)
- 서버가 바쁘면 잠깐 기다렸다 다시 하고, 그래도 안 되면 같은 회사의 다른 모델로 바꾼다.
외부 라이브러리 없이 파이썬 기본 urllib만 사용한다.
"""
import base64
import json
import re
import ssl
import time
import urllib.error
import urllib.request

from ai_text import ParseError, parse_json

PROVIDER_NAMES = {
    "gemini": "구글 Gemini (무료)",
    "groq": "Groq (무료)",
    "mistral": "Mistral (무료)",
    "openrouter": "OpenRouter (무료 모델)",
    "anthropic": "Claude (유료)",
    "openai": "ChatGPT (유료)",
}

# OpenAI와 같은 방식으로 요청하는 회사들의 주소
OPENAI_STYLE = {
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "mistral": "https://api.mistral.ai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
ANTHROPIC_URL = "https://api.anthropic.com/v1"

DEFAULT_MODELS = {
    "gemini": "gemini-flash-latest",
    "groq": "qwen/qwen3.8-27b",
    "mistral": "mistral-small-latest",
    "openrouter": "",
    "anthropic": "claude-haiku-5-5",
    "openai": "gpt-5-mini",
}

# 사진을 읽을 수 있는 모델 (앞에 있을수록 먼저 고름)
VISION_PREFS = {
    "mistral": ["mistral-small-latest", "mistral-medium-latest", "pixtral-large-latest",
                "ministral-14b-latest", "pixtral-12b-latest"],
}

LIST_TIMEOUT = 20
ANALYZE_TIMEOUT = 90
ASK_TIMEOUT = 45
ASK_TEMPERATURE = 0.2     # 공문 쓰기에서 Groq 에만: 낮을수록 같은 메모에 같은 답. Gemini 는 기본값을 권장해 건드리지 않음
ASK_MAX_IMAGES = 3        # 공문 사진: Groq 무료는 한 번에 3장까지
USER_AGENT = "GongmunDoumi/2.0"

# ------------------------------------------------------------------
# 프로그램에 고정해 둔 AI 지시문 (사용자가 바꾸지 않는 부분)
# ------------------------------------------------------------------
EXTRACT_PROMPT = """너는 한국 학교 행정실에 낼 '품의(구입 요청)'용 품목 목록을 만드는 도우미다.
첨부한 이미지는 온라인 쇼핑몰(G마켓, 쿠팡, 11번가, 이마트몰, 네이버쇼핑, S2B 학교장터 등)의
장바구니·주문서 화면 캡처이거나, 쇼핑몰에서 출력한 견적서다. 이미지가 여러 장이면 한 장바구니를
위아래로 나눠 찍은 것일 수 있으니, 겹쳐 보이는 같은 상품을 두 번 넣지 마라.

[반드시 지킬 규칙]
1. 구매할 상품만 읽는다.
   - 화면에 상품마다 체크박스(선택 표시)가 있으면, 체크(선택)된 상품만 넣는다.
   - 체크박스가 아예 없는 화면(주문서, 견적서, 체크박스 없는 쇼핑몰)이면 담긴 상품을 모두 넣는다.
   - 체크됐는지 확실히 알 수 없는 상품은 일단 넣고, warnings에 '○○: 선택 여부 확인 필요'라고 적는다.
   - '최저가 추천', '같은 상품 중 최저가', '함께 구매하면 좋은 상품', '최근 본 상품', 광고·추천 영역의
     상품은 장바구니에 담긴 상품이 아니므로 절대 넣지 않는다.
   - 체크가 해제되어 넣지 않은 상품만 excluded에 이름과 이유('체크 해제')를 적는다.
     추천·광고·최저가 상품은 excluded에도 적지 말고 그냥 무시한다.
1-1. 한 상품 아래에 옵션(선택 사항)이 여러 줄로 나뉘어 있고 줄마다 수량·가격이 따로 있으면,
   옵션마다 별도 항목으로 넣는다. 옵션 글자가 작거나 회색이어도 절대 빠뜨리지 않는다.
   이때 name은 상품명, option에는 그 옵션을 구분할 수 있게 짧게 적는다. 수량 칸(－ 1 ＋)과 가격이 있는 줄은 모두 한 항목이다.
2. 가격은 실제로 내는 최종 가격을 쓴다. 쿠폰·할인이 적용됐으면 적용 후 가격을 쓰고,
   줄이 그어진 원래 가격(정가)은 쓰지 않는다.
3. 업체(판매자)별 '주문금액', 전체 '총 결제금액' 같은 합계가 보이면, 네가 읽은 상품 금액을 더해
   그 합계와 맞는지 확인하고, 맞도록 어떤 가격을 써야 하는지 판단한다.
4. 배송비는 업체(판매자)별로 따로 읽는다. 무료배송이면 0이다. 배송비를 상품 항목에 넣지 않는다.
5. line_total은 그 상품 한 줄의 최종 금액(단가×수량)이다. unit_price는 1개당 최종 가격이다.
6. name_original에는 쇼핑몰 상품명을 그대로 적는다.
   name_short에는 검색용으로 덧붙인 단어(예: '학교 사무실 관공서 병원 개업 선물')를 빼고,
   물건이 무엇인지 알 수 있는 짧은 품명을 20자 이내로 적는다. 필요하면 브랜드를 앞에 둔다.
   '/'로 나열된 검색어나 '80종 모음' 같은 광고 문구도 뺀다. (예: '폼텍 라벨지', '롯데 꼬깔콘 고소한맛')
7. 크기·색상·용량 같은 규격은 읽지 않는다. option은 같은 상품이 옵션별로 여러 줄일 때만
   15자 이내로 적고(예: 'C 물류관리용'), 그 밖에는 빈 문자열로 둔다.
8. unit(단위)은 개, 박스, 세트, 팩, 권, 장, 롤, 병, 봉 중 알맞은 것을 고르고, 모르겠으면 '개'.
9. S2B 물품번호(또는 물품식별번호)가 보이면 s2b_no에 적고, 없으면 빈 문자열.
10. mall에는 쇼핑몰 이름(예: G마켓, 쿠팡, 11번가, 이마트몰, 네이버쇼핑, S2B)을 적는다. 모르면 빈 문자열.
11. 확실하지 않은 숫자나 글자가 있을 때만 warnings에 짧게(40자 이내) 적는다. 문제가 없으면 warnings는 빈 목록.
12. 숫자는 쉼표 없이 정수로 적는다. 금액이 안 보이면 null.
13. 모든 설명(warnings, excluded)은 한글로만 쓴다. 한자(漢字), 일본어(ひらがな·カタカナ), 중국어를 절대 섞지 않는다.
14. grand_total_shown은 '총 결제금액/최종 결제금액/총 주문금액'처럼 장바구니 전체 합계가 보일 때만 적는다.
    업체(스토어)별 주문금액을 grand_total_shown에 넣지 않는다. 전체 합계가 안 보이면 null.

[출력 형식] 아래 JSON 하나만 출력한다. 다른 설명은 쓰지 않는다.
{
  "mall": "G마켓",
  "stores": [
    {
      "store": "판매자 이름",
      "shipping_fee": 2500,
      "store_total_shown": 166000,
      "items": [
        {
          "name_original": "쇼핑몰 상품명",
          "name_short": "짧은 품명",
          "option": "",
          "s2b_no": "",
          "quantity": 1,
          "unit": "개",
          "unit_price": 163500,
          "line_total": 163500
        }
      ]
    }
  ],
  "grand_total_shown": 182380,
  "excluded": [{"name": "빼낸 상품 이름", "reason": "추천 상품"}],
  "warnings": []
}
"""

USER_TEXT = "첨부한 이미지를 위 규칙대로 읽어 JSON 하나로만 답해 줘."


class AIError(Exception):
    def __init__(self, msg, code=0):
        super().__init__(msg)
        self.code = code


def short_name(provider):
    return PROVIDER_NAMES.get(provider, provider).split(" (")[0]


# ------------------------------------------------------------------
def detect_provider(key: str) -> str:
    key = (key or "").strip()
    if key.startswith("AIza") or key.startswith("AQ."):   # 구글: 예전 키 AIza…, 새 키 AQ.…
        return "gemini"
    if key.startswith("gsk_"):
        return "groq"
    if key.startswith("sk-ant-"):
        return "anthropic"
    if key.startswith("sk-or-"):
        return "openrouter"
    if key.startswith("sk-"):
        return "openai"
    return ""          # Mistral 키는 모양이 정해져 있지 않아 설정에서 직접 고름


def _ssl_context():
    ctx = ssl.create_default_context()
    try:
        ctx.load_default_certs()
    except Exception:
        pass
    return ctx


# 키처럼 보이는 글자 (구글 AIza…·AQ.…, Groq gsk_…, sk-…)
_KEY_LIKE = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|AQ\.[0-9A-Za-z_\-\.]{20,}|gsk_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z_\-]{20,})")


def mask(text, secrets=()):
    """오류 글에 키가 섞여 나와도 화면에 보이지 않게 가린다."""
    s = str(text)
    for k in secrets:
        if k and len(k) >= 8:
            s = s.replace(k, "(키 가림)")
    return _KEY_LIKE.sub("(키 가림)", s)


def _auth_headers(provider, key):
    if provider == "gemini":
        return {"x-goog-api-key": key}
    if provider == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    return {"Authorization": "Bearer " + key}


def _request(url, provider, key, body=None, timeout=ANALYZE_TIMEOUT):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    h = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    h.update(_auth_headers(provider, key))
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            detail = ""
        code = 401 if _is_key_problem(e.code, detail) else e.code
        raise AIError(friendly_http_error(e.code, mask(detail, [key])), code) from None
    except urllib.error.URLError as e:
        if "timed out" in str(e.reason).lower():
            raise AIError("AI 답이 너무 오래 걸려 그만두었어요.", 504) from None
        raise AIError("인터넷 연결을 확인해 주세요. (AI 서버에 접속하지 못했어요)\n" + mask(e.reason, [key])) from None
    except json.JSONDecodeError:
        raise AIError("AI 서버 답을 읽지 못했어요.", 502) from None
    except (TimeoutError, OSError) as e:
        if "timed out" in str(e).lower() or isinstance(e, TimeoutError):
            raise AIError("AI 답이 너무 오래 걸려 그만두었어요.", 504) from None
        raise AIError("연결 중 문제가 생겼어요. (" + mask(e, [key]) + ")") from None


def _is_key_problem(code, detail):
    low = (detail or "").lower()
    return code in (401, 403) or any(k in low for k in (
        "api_key_invalid", "api key not valid", "invalid x-api-key", "invalid api key"))


def friendly_http_error(code, detail=""):
    low = (detail or "").lower()
    if _is_key_problem(code, detail):
        msg = "키가 올바르지 않아요. 설정에서 키를 다시 복사해 넣어 주세요. (앞뒤 빈칸, 빠진 글자, 회사 확인)"
    elif code == 404:
        msg = "AI 모델을 찾을 수 없어요. 설정에서 [연결 확인]을 다시 눌러 모델을 새로 골라 주세요."
    elif code == 429 or "quota" in low:
        msg = "사용 한도를 넘었어요. 1~2분 뒤에 다시 하거나 다른 회사 키를 써 보세요. (무료 키는 1분·하루 사용량 제한이 있어요)"
    elif code == 413:
        msg = "사진이 너무 커요. 필요한 부분만 캡처하거나 몇 장으로 나눠 주세요."
    elif code >= 500:
        msg = "AI 회사 서버가 지금 바빠요. 잠시 후 다시 해 주세요."
    else:
        msg = f"AI 요청이 실패했어요. (오류 번호 {code})"
    short = re.sub(r"\s+", " ", detail or "")[:300]
    return msg + ("\n\n[자세한 내용] " + short if short else "")


def _version_key(name):
    nums = re.findall(r"\d+(?:\.\d+)?", name)
    return [float(n) for n in nums] or [0.0]


# ------------------------------------------------------------------
# 모델 목록 → 자동 선택
# ------------------------------------------------------------------
def list_models(provider, key):
    """[(모델 이름, 사진을 읽을 수 있는지 True/False/None)]"""
    if provider == "gemini":
        res = _request(GEMINI_URL + "/models?pageSize=1000", provider, key, timeout=LIST_TIMEOUT)
        return [(m.get("name", "").replace("models/", ""), None) for m in res.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
    if provider == "anthropic":
        res = _request(ANTHROPIC_URL + "/models?limit=100", provider, key, timeout=LIST_TIMEOUT)
        return [(m.get("id"), True) for m in res.get("data", [])]
    if provider in OPENAI_STYLE:
        res = _request(OPENAI_STYLE[provider] + "/models", provider, key, timeout=LIST_TIMEOUT)
        out = []
        for m in res.get("data", []):
            vision = None
            if provider == "mistral":
                vision = bool((m.get("capabilities") or {}).get("vision"))
            elif provider == "openrouter":
                mods = ((m.get("architecture") or {}).get("input_modalities")) or []
                vision = "image" in mods
            out.append((m.get("id"), vision))
        return out
    raise AIError("어느 회사의 API 키인지 알 수 없습니다. 설정의 'AI 회사'에서 직접 골라 주세요.")


_GEMINI_BAD = ("tts", "image", "live", "audio", "embed", "preview", "exp", "thinking", "omni",
               "banana", "native", "robotics", "computer", "learnlm", "aqa", "transcribe")


def pick_models(provider, models):
    """사진을 읽는 모델 고르기 (품의) → (기본 모델, 대신 쓸 모델 목록, 설정 화면에 보여 줄 목록)"""
    names = [m for m, _ in models if m]
    vision = {m: v for m, v in models}

    if provider == "gemini":
        flash = [m for m in names if m.startswith("gemini-") and "flash" in m and "lite" not in m
                 and not any(x in m for x in _GEMINI_BAD)]
        lite = [m for m in names if m.startswith("gemini-") and "flash-lite" in m
                and not any(x in m for x in _GEMINI_BAD)]
        gemma = [m for m in names if m.startswith("gemma-") and m.endswith("-it")
                 and not re.search(r"-(1b|270m|e2b|e4b)-", m)]
        flash.sort(key=_version_key, reverse=True)
        lite.sort(key=_version_key, reverse=True)
        gemma.sort(key=lambda m: _version_key(m), reverse=True)
        chosen = "gemini-flash-latest" if "gemini-flash-latest" in names else (flash[0] if flash else DEFAULT_MODELS["gemini"])
        order = [m for m in flash if m != chosen][:2] + lite[:1] + gemma[:1]
        shown = [chosen] + [m for m in flash + lite + gemma if m != chosen]
        return chosen, order, shown

    if provider == "groq":
        # Groq는 사진을 읽는 모델이 자주 바뀌어서 이름 모양으로 찾는다
        def rank(m):
            low = m.lower()
            if "qwen" in low and ("vl" in low or re.search(r"qwen\d", low.replace("/", ""))):
                return 0
            if any(k in low for k in ("muse", "scout", "maverick", "vision", "-vl")):
                return 1
            return 9
        cands = [m for m in names if rank(m) < 9 and "guard" not in m.lower()]
        cands.sort(key=lambda m: (rank(m), [-v for v in _version_key(m)]))
        if not cands:
            raise AIError("지금 Groq에서 사진을 읽을 수 있는 모델을 찾지 못했습니다.", 404)
        return cands[0], cands[1:3], cands

    if provider in VISION_PREFS:
        avail = [m for m in VISION_PREFS[provider] if m in names]
        if provider == "mistral":
            avail += sorted([m for m in names if vision.get(m) and m not in avail and "latest" in m],
                            key=_version_key, reverse=True)
        if not avail:
            avail = [DEFAULT_MODELS[provider]]
        return avail[0], avail[1:3], avail

    if provider == "openrouter":
        free = [m for m in names if m.endswith(":free") and vision.get(m)]
        rank = ("qwen", "gemini", "gemma", "llama-4", "mistral", "nemotron")
        free.sort(key=lambda m: next((i for i, k in enumerate(rank) if k in m), 99))
        if not free:
            raise AIError("지금 OpenRouter에 사진을 읽을 수 있는 무료 모델이 없습니다. 다른 회사 키를 써 주세요.")
        return free[0], free[1:3], free

    if provider == "anthropic":
        haiku = sorted([m for m in names if "haiku" in m], key=_version_key, reverse=True)
        chosen = haiku[0] if haiku else (names[0] if names else DEFAULT_MODELS["anthropic"])
        return chosen, [], [chosen] + [m for m in names if m != chosen]

    if provider == "openai":
        mini = sorted([m for m in names if re.fullmatch(r"gpt-\d+(\.\d+)?-mini", m)], key=_version_key, reverse=True)
        chosen = mini[0] if mini else DEFAULT_MODELS["openai"]
        shown = [chosen] + [m for m in names if m.startswith("gpt-") and m != chosen and not any(
            x in m for x in ("audio", "realtime", "transcribe", "tts", "search", "image"))]
        return chosen, mini[1:2], shown

    return DEFAULT_MODELS.get(provider, ""), [], []


def pick_text_models(provider, models):
    """글 쓰는 모델 고르기 (공문) → {"model": 글 쓰기 기본, "fallbacks": [대신 쓸 모델], "vision": [사진도 읽는 모델]}

    vision 이 빈 목록이면 model·fallbacks 가 사진도 읽을 수 있다는 뜻 (Gemini·Claude·ChatGPT)."""
    names = [m for m, _ in models if m]
    vision = {m: v for m, v in models}

    if provider == "gemini":
        ok = [m for m in names if m.startswith("gemini-") and not any(x in m for x in _GEMINI_BAD)]
        flash = sorted([m for m in ok if "flash" in m and "lite" not in m and "latest" not in m],
                       key=_version_key, reverse=True)
        lite = sorted([m for m in ok if "flash-lite" in m and "latest" not in m], key=_version_key, reverse=True)
        gemma = sorted([m for m in names if m.startswith("gemma-") and m.endswith("-it")
                        and not re.search(r"-(1b|270m|e2b|e4b)-", m)], key=_version_key, reverse=True)
        chosen = "gemini-flash-latest" if "gemini-flash-latest" in names else (flash[0] if flash else "")
        if not chosen:
            raise AIError("지금 Gemini에서 쓸 수 있는 모델을 찾지 못했어요.", 404)
        fallbacks = [m for m in flash if m != chosen][:2] + lite[:1]
        return {"model": chosen, "fallbacks": fallbacks, "vision": []}

    if provider == "groq":
        low = {m: m.lower() for m in names}
        bad = ("guard", "whisper", "orpheus", "tts", "allam", "compound")

        def is_vision(m):
            s = low[m]
            return ("qwen" in s and ("vl" in s or re.search(r"qwen\d", s.replace("/", "")))) or \
                any(k in s for k in ("scout", "maverick", "vision", "-vl", "muse"))

        def text_rank(m):          # 글 쓰기: 큰 gpt-oss → 사진도 읽는 qwen 등 → llama → 작은 gpt-oss
            s = low[m]
            if "gpt-oss-120b" in s:
                return 0
            if is_vision(m):
                return 1
            if "llama" in s and ("70b" in s or "versatile" in s):
                return 2
            if "gpt-oss" in s:
                return 3
            return 9
        usable = [m for m in names if not any(b in low[m] for b in bad)]
        text = sorted([m for m in usable if text_rank(m) < 9],
                      key=lambda m: (text_rank(m), [-v for v in _version_key(m)]))
        vis = sorted([m for m in usable if is_vision(m)], key=lambda m: [-v for v in _version_key(m)])
        if not text:
            raise AIError("지금 Groq에서 글을 쓸 수 있는 모델을 찾지 못했어요.", 404)
        return {"model": text[0], "fallbacks": text[1:3], "vision": vis[:2]}

    if provider == "mistral":
        pref = ["mistral-small-latest", "mistral-medium-latest", "mistral-large-latest"]
        avail = [m for m in pref if m in names] or ["mistral-small-latest"]
        vis = [m for m in avail if vision.get(m)] + sorted(
            [m for m in names if vision.get(m) and "latest" in m and m not in avail], key=_version_key, reverse=True)
        return {"model": avail[0], "fallbacks": avail[1:2], "vision": vis[:2]}

    if provider == "openrouter":
        free = [m for m in names if m.endswith(":free")]
        rank = ("qwen", "gemini", "gemma", "llama-4", "mistral", "nemotron")
        free.sort(key=lambda m: next((i for i, k in enumerate(rank) if k in m), 99))
        if not free:
            raise AIError("지금 OpenRouter에 무료 모델이 없어요. 다른 회사 키를 써 주세요.")
        return {"model": free[0], "fallbacks": free[1:3], "vision": [m for m in free if vision.get(m)][:2]}

    if provider == "anthropic":
        haiku = sorted([m for m in names if "haiku" in m], key=_version_key, reverse=True)
        chosen = haiku[0] if haiku else (names[0] if names else "")
        if not chosen:
            raise AIError("Claude 모델 목록이 비어 있어요.", 404)
        return {"model": chosen, "fallbacks": [], "vision": []}

    if provider == "openai":
        mini = sorted([m for m in names if re.fullmatch(r"gpt-\d+(\.\d+)?-mini", m)], key=_version_key, reverse=True)
        if not mini:
            raise AIError("ChatGPT 모델 목록에서 알맞은 모델을 찾지 못했어요.", 404)
        return {"model": mini[0], "fallbacks": mini[1:2], "vision": []}

    raise AIError("알 수 없는 AI 회사예요.")


def text_models(key, provider):
    """모델 목록을 새로 받아 글 쓰는 모델을 고른다 → pick_text_models 와 같은 모양"""
    return pick_text_models(provider, list_models(provider, key))


def test_connection(key, provider=""):
    """키 확인 → (provider, {"model", "fallbacks", "shown": 화면용 목록, "text": 글 쓰는 모델 또는 None})
    model·fallbacks 는 사진을 읽는 모델(품의), text 는 공문 쓰기용."""
    provider = provider or detect_provider(key)
    if not provider:
        raise AIError("키 모양으로 회사를 알 수 없어요. 설정의 '기타 회사'에서 회사를 직접 골라 주세요.")
    models = list_models(provider, key)
    chosen, fallbacks, shown = pick_models(provider, models)
    try:
        text = pick_text_models(provider, models)
    except AIError:
        text = None          # 글 쓰는 모델은 공문을 쓸 때 다시 찾는다
    return provider, {"model": chosen, "fallbacks": fallbacks, "shown": shown, "text": text}


# ------------------------------------------------------------------
# 글(+사진) 한 번 보내기 — 품의·공문이 함께 쓴다
# ------------------------------------------------------------------
def _parse_json(text):
    try:
        return parse_json(text)
    except ParseError as e:
        raise AIError(str(e), 422) from None


def _call(provider, key, model, prompt, images=(), after="", json_for=("openai", "groq"),
          temperature=None, max_tokens=4000, timeout=ASK_TIMEOUT):
    """images: [(mime, bytes)]. AI 가 쓴 글자를 그대로 돌려준다.

    after: 사진 뒤에 붙이는 짧은 부탁 (있으면 prompt 는 규칙, after 는 부탁)
    json_for: JSON 으로만 답하게 강제할 OpenAI 방식 회사 / temperature: Groq 에만 쓴다"""
    b64s = [(mime, base64.b64encode(data).decode("ascii")) for mime, data in images]
    if provider == "gemini":
        parts = [{"text": prompt}] + [{"inline_data": {"mime_type": m, "data": d}} for m, d in b64s]
        if after:
            parts.append({"text": after})
        body = {"contents": [{"role": "user", "parts": parts}]}
        if not model.startswith("gemma"):          # Gemma 모델은 JSON 강제 기능이 없음
            body["generationConfig"] = {"responseMimeType": "application/json"}
        res = _request(f"{GEMINI_URL}/models/{model}:generateContent", provider, key, body, timeout)
        try:
            cand = res["candidates"][0]
            return "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought"))
        except (KeyError, IndexError, TypeError):
            reason = json.dumps(res.get("promptFeedback") or res.get("candidates") or "", ensure_ascii=False)[:200]
            raise AIError("AI가 답을 주지 않았어요. " + reason, 422) from None

    if provider == "anthropic":
        content = [{"type": "image", "source": {"type": "base64", "media_type": m, "data": d}} for m, d in b64s]
        content.append({"type": "text", "text": after or prompt})
        body = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": content}]}
        if after:
            body["system"] = prompt
        res = _request(ANTHROPIC_URL + "/messages", provider, key, body, timeout)
        return "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")

    if provider in OPENAI_STYLE:
        text = prompt + ("\n\n" + after if after else "")
        content = text
        if b64s:
            content = [{"type": "text", "text": text}]
            content += [{"type": "image_url", "image_url": {"url": f"data:{m};base64,{d}"}} for m, d in b64s]
        body = {"model": model, "messages": [{"role": "user", "content": content}]}
        if provider == "groq" and temperature is not None:
            body["temperature"] = temperature
        if provider in json_for:
            body["response_format"] = {"type": "json_object"}
        res = _request(OPENAI_STYLE[provider] + "/chat/completions", provider, key, body, timeout)
        try:
            text = res["choices"][0]["message"]["content"]
            if isinstance(text, list):
                text = "".join(c.get("text", "") for c in text if isinstance(c, dict))
            return text or ""
        except (KeyError, IndexError, TypeError):
            raise AIError("AI가 답을 주지 않았어요.", 422) from None

    raise AIError("알 수 없는 AI 회사예요. 설정에서 API 키를 확인해 주세요.")


# ------------------------------------------------------------------
# 품의: 사진 → 품목 JSON
# ------------------------------------------------------------------
def analyze_images(provider, key, model, images):
    """images: [(mime, bytes), ...]  → dict"""
    if not images:
        raise AIError("장바구니 사진이 없습니다.")
    return _parse_json(_call(provider, key, model or DEFAULT_MODELS.get(provider, ""), EXTRACT_PROMPT, images,
                             after=USER_TEXT, json_for=("openai",), max_tokens=8000, timeout=ANALYZE_TIMEOUT))


# ------------------------------------------------------------------
# 서버가 바쁠 때: 잠깐 기다렸다 한 번 더 → 그래도 안 되면 다른 모델로
# ------------------------------------------------------------------
BUSY_CODES = (500, 502, 503, 504)
NEXT_MODEL_CODES = (400, 404, 413, 422, 429)


def analyze_with_retry(provider, key, model, images, fallbacks=None, progress=None):
    model = model or DEFAULT_MODELS.get(provider, "")
    if fallbacks is None:
        fallbacks = []
    order = [model] + [m for m in fallbacks if m and m != model]
    last = None
    for mi, m in enumerate(order):
        for attempt in range(2):                     # 같은 모델은 최대 2번
            if progress:
                if mi == 0 and attempt == 0:
                    progress(f"AI가 읽는 중… (사진 {len(images)}장)")
                elif attempt == 0:
                    progress(f"서버가 바빠 다른 모델로 읽는 중… ({mi + 1}/{len(order)})")
                else:
                    progress("AI 서버가 바빠 한 번 더 시도 중…")
            try:
                result = analyze_images(provider, key, m, images)
                if isinstance(result, dict):
                    result["_model_used"] = m
                return result
            except AIError as e:
                last = e
                if e.code in (401, 403):
                    raise                            # 키 문제는 바로 알림
                if e.code in BUSY_CODES and attempt == 0 and e.code != 504:
                    time.sleep(2)
                    continue                         # 같은 모델로 한 번 더
                if e.code in BUSY_CODES or e.code in NEXT_MODEL_CODES:
                    break                            # 다음 모델로
                raise
    if last and last.code in BUSY_CODES:
        raise AIError("지금 AI 서버에 사람이 몰려 여러 모델로 시도했지만 실패했습니다.\n"
                      "1~2분 뒤에 다시 누르거나, 설정에서 다른 무료 회사(Groq 등) 키를 넣어 보세요.\n"
                      "(키나 프로그램 문제는 아닙니다)", last.code)
    raise last or AIError("AI 요청이 실패했습니다.")


# ------------------------------------------------------------------
# 사진을 몇 장씩 나눠 보내고 결과 합치기 (1분당 사용량이 작은 Groq용)
# ------------------------------------------------------------------
CHUNK_SIZE = {"groq": 2}


def _merge_results(parts):
    merged = {"mall": "", "stores": [], "grand_total_shown": None, "excluded": [], "warnings": []}
    seen = set()
    for r in parts:
        merged["mall"] = merged["mall"] or r.get("mall") or ""
        for st in r.get("stores") or []:
            items = []
            for it in st.get("items") or []:
                key = (str(it.get("name_original") or it.get("name_short") or "").strip(), it.get("line_total"))
                if key in seen:          # 캡처가 겹쳐 같은 상품이 두 번 읽힌 경우
                    continue
                seen.add(key)
                items.append(it)
            if not items:
                continue
            same = next((s for s in merged["stores"] if s.get("store") and s.get("store") == st.get("store")), None)
            if same:
                same["items"] += items
                same["shipping_fee"] = max(same.get("shipping_fee") or 0, st.get("shipping_fee") or 0)
                same["store_total_shown"] = same.get("store_total_shown") or st.get("store_total_shown")
            else:
                merged["stores"].append(dict(st, items=items))
        g = r.get("grand_total_shown")
        if g not in (None, ""):
            try:   # 나눠 읽으면 일부 사진의 합계만 보일 수 있으니 가장 큰 값을 전체 합계로 본다
                merged["grand_total_shown"] = max(int(g), int(merged["grand_total_shown"] or 0))
            except (TypeError, ValueError):
                pass
        merged["excluded"] += r.get("excluded") or []
        merged["warnings"] += r.get("warnings") or []
    return merged


def analyze_provider(cfg, images):
    """회사 하나로 읽기. 모델 이름이 바뀌어 404가 나면 목록을 새로 받아 한 번 더 한다."""
    try:
        return _analyze_provider(cfg, images)
    except AIError as e:
        if e.code != 404:
            raise
        _, picked = test_connection(cfg["key"], cfg["provider"])
        chosen, fb = picked["model"], picked["fallbacks"]
        out = _analyze_provider(dict(cfg, model=chosen, fallbacks=fb), images)
        out["_new_model"] = {"provider": cfg["provider"], "model": chosen, "fallbacks": fb}
        return out


def _analyze_provider(cfg, images):
    """회사 하나로 읽기 (필요하면 나눠 보내기 + 바쁘면 다른 모델)."""
    p, key, model, fb = cfg["provider"], cfg["key"], cfg.get("model"), cfg.get("fallbacks") or []
    size = CHUNK_SIZE.get(p)
    if not size or len(images) <= size:
        return analyze_with_retry(p, key, model, images, fb)
    parts, used = [], None
    for i in range(0, len(images), size):
        chunk = images[i:i + size]
        for attempt in range(3):
            try:
                r = analyze_with_retry(p, key, model, chunk, fb)
                break
            except AIError as e:
                if e.code == 429 and attempt < 2:      # 1분 사용량 초과 → 잠깐 쉬었다 다시
                    time.sleep(15)
                    continue
                raise
        used = r.pop("_model_used", used)
        parts.append(r)
    out = _merge_results(parts)
    out["_model_used"] = used
    return out


# ------------------------------------------------------------------
# 여러 회사에 동시에 보내기
#   - 첫 번째 회사(보통 Gemini) 답을 PREFER_SECONDS초까지 기다림
#   - 그 뒤에는 먼저 도착한 답을 씀
# ------------------------------------------------------------------
PREFER_SECONDS = 20


def _sum_total(r):
    total = 0
    for st in r.get("stores") or []:
        for it in st.get("items") or []:
            try:
                total += int(it.get("line_total") or 0) or int(it.get("unit_price") or 0) * int(it.get("quantity") or 1)
            except (TypeError, ValueError):
                pass
        try:
            total += int(st.get("shipping_fee") or 0)
        except (TypeError, ValueError):
            pass
    return total


def analyze_multi(configs, images, progress=None):
    import concurrent.futures as cf
    if not configs:
        raise AIError("설정에서 API 키를 먼저 넣어 주세요.")
    names = " · ".join(PROVIDER_NAMES.get(c["provider"], c["provider"]).split(" (")[0] for c in configs)
    if progress:
        progress(f"AI가 읽는 중… ({names}, 사진 {len(images)}장)")
    pool = cf.ThreadPoolExecutor(max_workers=len(configs))
    futs = {pool.submit(analyze_provider, c, images): c["provider"] for c in configs}
    first = configs[0]["provider"]
    first_fut = next(f for f, p in futs.items() if p == first)
    results, errors = {}, {}

    def collect(f):
        p = futs[f]
        try:
            results[p] = f.result()
        except Exception as e:
            errors[p] = e

    try:
        try:
            first_fut.result(timeout=PREFER_SECONDS)
        except cf.TimeoutError:
            if progress and len(configs) > 1:
                progress("첫 번째 AI가 느려서 먼저 끝나는 쪽을 기다리는 중…")
        except Exception:
            pass
        for f in [f for f in futs if f.done()]:
            collect(f)
        winner = first if first in results else next((p for p in results), None)
        if winner is None:
            for f in cf.as_completed([f for f in futs if not f.done()]):
                collect(f)
                if futs[f] in results:
                    winner = futs[f]
                    break
        if winner is None:
            # 모두 실패 → 가장 쓸모 있는 오류 알려 주기
            err = errors.get(first) or next(iter(errors.values()))
            if isinstance(err, AIError):
                if len(errors) > 1:
                    raise AIError("연결한 AI가 모두 실패했습니다.\n\n" + "\n\n".join(
                        f"[{PROVIDER_NAMES.get(p, p)}] {str(e).splitlines()[0]}" for p, e in errors.items()), err.code)
                raise err
            raise AIError(f"예상하지 못한 오류가 났습니다.\n{err}")

        out = results[winner]
        out["_provider_used"] = winner
        # 다른 회사 답도 이미 와 있으면 합계를 맞춰 본다
        for p, r in results.items():
            if p != winner:
                a, b = _sum_total(out), _sum_total(r)
                if a and b and a != b:
                    out.setdefault("warnings", []).append(
                        f"AI마다 읽은 합계가 다릅니다: {PROVIDER_NAMES.get(winner, winner).split(' (')[0]} {a:,}원 / "
                        f"{PROVIDER_NAMES.get(p, p).split(' (')[0]} {b:,}원. 금액을 꼭 확인해 주세요.")
        return out
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


# ------------------------------------------------------------------
# 품의 제목·개요 쓰기 (글자만 보내는 짧은 요청)
# ------------------------------------------------------------------
BODY_PROMPT = """너는 한국 중학교 교사가 에듀파인에 올리는 '물품 구입 품의'의 제목과 개요를 쓰는 도우미다.

[정보]
- 구입 목적: {purpose}
- 사용 날짜(시기): {use_date}
- 구매처: {store}
- 품목: {items}
- 내역 요약(글자 그대로 사용): {summary}
- 소요예산(글자 그대로 사용): {budget}
- 관련 근거: {related}

[규칙]
1. 아래 [형식]을 그대로 따른다. 번호, 기호, 들여쓰기(가.~ 앞 공백 2칸), 빈 줄을 바꾸지 않는다.
2. 학교 공문 말투로 쓴다. 2번 문장은 '~ 관련 물품을 아래와 같이 구입하고자 합니다.'로 끝낸다.
3. '나. 용도'는 목적과 품목을 보고 30자 이내 한 줄로 구체적으로 쓴다. 끝에 마침표를 찍지 않는다.
4. 사용 날짜가 '없음'이면 '다. 사용 일자' 줄을 빼고 그 뒤 번호(라→다, 마→라)를 당긴다.
5. 내역 요약, 소요예산, 사용 날짜는 주어진 글자를 한 글자도 바꾸지 않는다. 숫자를 새로 계산하지 않는다.
   (날짜는 이미 공문 형식 '2026. 12. 21.(월)'로 되어 있다)
8. 한글로만 쓴다. 한자·일본어·중국어를 섞지 않는다.
6. 구매처가 '없음'이면 구매방법 줄에 '인터넷 구매'라고만 쓴다.
7. 제목은 '○○ 물품 구입' 꼴로 25자 이내로 쓴다.

[형식]
1. 관련: {related}
2. (목적을 다듬은 말) 관련 물품을 아래와 같이 구입하고자 합니다.
  가. 내역: {summary}
  나. 용도: (한 줄)
  다. 사용 일자: (사용 날짜)
  라. 소요예산: {budget}
  마. 구매방법: (구매처) 인터넷 구매

붙임  {attach}  끝.

[출력] 아래 JSON 하나만 출력한다. body의 줄바꿈은 \\n 으로 쓴다.
{{"title": "제목", "body": "개요 전체"}}
"""


def write_body(configs, facts, progress=None):
    """facts: purpose, use_date, store, items, summary, budget, related, attach → {"title", "body"}"""
    if not configs:
        raise AIError("설정에서 API 키를 먼저 넣어 주세요.")
    f = {k: (str(v).strip() if v not in (None, "") else "없음") for k, v in facts.items()}
    prompt = BODY_PROMPT.format(**f)
    errors = []
    for cfg in configs:
        p = cfg["provider"]
        models = [cfg.get("model") or DEFAULT_MODELS.get(p, "")] + (cfg.get("fallbacks") or [])[:1]
        for m in models:
            if progress:
                progress(f"{PROVIDER_NAMES.get(p, p).split(' (')[0]}가 본문을 쓰는 중…")
            try:
                data = _parse_json(_call(p, cfg["key"], m, prompt, max_tokens=2000))
                title = str(data.get("title") or "").strip()
                body = str(data.get("body") or "").replace("\\n", "\n").strip()
                if facts["budget"] not in body:
                    raise AIError("AI가 금액을 바꿔 써서 사용하지 않았습니다.", 422)
                if "끝." not in body:
                    body += f"\n\n붙임  {facts['attach']}  끝."
                return {"title": title, "body": body, "_provider_used": p}
            except AIError as e:
                errors.append(f"[{PROVIDER_NAMES.get(p, p).split(' (')[0]}] {str(e).splitlines()[0]}")
                if e.code in (401, 403):
                    break
    raise AIError("AI로 본문을 쓰지 못했습니다. 기본 틀을 그대로 쓰거나 잠시 후 다시 눌러 주세요.\n\n"
                  + "\n".join(errors))


# ------------------------------------------------------------------
# 공문 쓰기: 먼저 쓸 회사부터 차례로
# ------------------------------------------------------------------
def models_for(cfg, with_images):
    """이번 요청에 차례로 써 볼 모델들. 사진이 있으면 사진을 읽는 모델만."""
    order = [cfg.get("model") or ""] + list(cfg.get("fallbacks") or [])
    if with_images and cfg.get("vision"):
        order = list(cfg["vision"])
    out = []
    for m in order:
        if m and m not in out:
            out.append(m)
    return out


def _ask_provider(cfg, prompt, images, check, progress):
    """회사 하나로: 모델마다 (바쁘면 2초 뒤 1번 더) → 다음 모델. 성공하면 (data, model)."""
    p, key = cfg["provider"], cfg["key"]
    order = models_for(cfg, bool(images))
    if not order:
        raise AIError(f"{short_name(p)}에 쓸 모델이 정해지지 않았어요. 설정에서 [연결 확인]을 눌러 주세요.", 404)
    if images and p == "groq" and not cfg.get("vision"):
        raise AIError("지금 Groq에는 사진을 읽는 모델이 없어요.", 404)
    last = None
    retried = False                                   # 바쁠 때 다시 하기는 회사마다 1번만 (그다음은 바로 다른 모델로)
    for mi, m in enumerate(order):
        for attempt in range(2):                      # 같은 모델은 최대 2번 (바쁠 때만 1번 더)
            if progress:
                if attempt:
                    progress(f"{short_name(p)} 서버가 바빠 한 번 더 시도 중…")
                elif mi:
                    progress(f"{short_name(p)}의 다른 모델로 쓰는 중… ({mi + 1}/{len(order)})")
                else:
                    progress(f"{short_name(p)}가 쓰는 중…")
            try:
                data = _parse_json(_call(p, key, m, prompt, images, temperature=ASK_TEMPERATURE))
                if check:
                    check(data)                       # 금액·날짜가 바뀌었으면 AIError(422) → 다음
                return data, m
            except AIError as e:
                last = e
                if e.code == 401:
                    raise                             # 키 문제는 다른 모델로 해도 같음
                if e.code in BUSY_CODES and e.code != 504 and attempt == 0 and not retried:
                    retried = True
                    time.sleep(2)
                    continue
                if e.code in BUSY_CODES or e.code in NEXT_MODEL_CODES:
                    break                             # 다음 모델로
                raise
    raise last or AIError("AI 요청이 실패했어요.")


def ask(configs, prompt, images=(), check=None, progress=None):
    """먼저 쓸 회사부터 차례로 보내 JSON 하나를 받는다.

    configs: [{"provider", "key", "model", "fallbacks", "vision"}] (settings.text_configs())
    check(data): 답을 검사해 쓰면 안 되면 AIError 를 낸다 → 다음 모델·회사로
    돌려주는 값: {"data": dict, "provider": 회사, "model": 모델, "new_models": {회사: 새로 고른 모델}}
    """
    if not configs:
        raise AIError("설정에서 API 키를 먼저 넣어 주세요.")
    images = list(images or [])
    if len(images) > ASK_MAX_IMAGES:
        raise AIError(f"사진은 {ASK_MAX_IMAGES}장까지만 넣을 수 있어요.")
    errors, new_models = [], {}
    for cfg in configs:
        p = cfg["provider"]
        try:
            try:
                data, model = _ask_provider(cfg, prompt, images, check, progress)
            except AIError as e:
                if e.code != 404:
                    raise
                # 모델 이름이 바뀌었거나 아직 안 골랐음 → 목록을 새로 받아 다시 고르고 한 번 더
                if progress:
                    progress(f"{short_name(p)}에서 쓸 모델을 고르는 중…")
                picked = text_models(cfg["key"], p)
                new_models[p] = picked
                data, model = _ask_provider(dict(cfg, **picked), prompt, images, check, progress)
            return {"data": data, "provider": p, "model": model, "new_models": new_models}
        except AIError as e:
            errors.append((p, e))
    if len(errors) == 1:
        raise errors[0][1]
    code = errors[0][1].code
    raise AIError("연결한 AI가 모두 실패했어요.\n\n" + "\n".join(
        f"[{short_name(p)}] {str(e).splitlines()[0]}" for p, e in errors), code)
