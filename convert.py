"""금액·날짜 변환 (품의와 공문이 함께 쓴다 — tests/test_convert.py 로 검사).

금액: 416690 / 416,690 / 금416,690원  →  금416,690원(금사십일만육천육백구십원)
날짜: 6/10, 6.10, 2026-6-10, 2026. 6. 10., 6월 10일  →  2026. 6. 10.(수)

모든 함수는 (성공여부, 결과 글자 또는 실패 이유) 를 돌려준다.
"""
import re
from datetime import date

DIGITS = "영일이삼사오육칠팔구"
SMALL_UNITS = ["", "십", "백", "천"]
BIG_UNITS = ["", "만", "억", "조", "경"]
MAX_MONEY = 10 ** 16 - 1          # 9999조 9999억 ... 까지
WEEKDAYS = "월화수목금토일"


# ── 금액 ──────────────────────────────────────────────────
def _group_to_korean(n: int, il_before_cheon: bool) -> str:
    """0~9999 를 한글로. 십·백 앞의 1은 읽지 않고(십, 백), 천 앞의 1은 설정에 따라 '일천'."""
    out = ""
    for pos in (3, 2, 1, 0):
        d = (n // 10 ** pos) % 10
        if d == 0:
            continue
        if pos == 0:
            out += DIGITS[d]
        elif d == 1:
            out += ("일" if pos == 3 and il_before_cheon else "") + SMALL_UNITS[pos]
        else:
            out += DIGITS[d] + SMALL_UNITS[pos]
    return out


def number_to_korean(n: int, il_before_cheon: bool = True) -> str:
    """정수를 한글 금액 읽기로. 예: 14210890 → 일천사백이십일만팔백구십"""
    if n == 0:
        return "영"
    if n < 0:                         # 할인 줄 등으로 합계가 음수면 한글로 읽지 않는다
        return ""
    parts = []
    for i in range(len(BIG_UNITS)):
        g = (n // 10000 ** i) % 10000
        if g:
            parts.append(_group_to_korean(g, il_before_cheon) + BIG_UNITS[i])
    return "".join(reversed(parts))


_MONEY_RE = re.compile(r"^\s*(?:금\s*)?([0-9][0-9,]*)\s*(?:원\s*(?:정)?)?\s*$")


def parse_money(text: str):
    """선택한 글자에서 금액 숫자를 꺼낸다. (성공, 정수 또는 실패 이유)"""
    t = (text or "").strip()
    if not t:
        return False, "변환할 금액을 먼저 선택하세요"
    # 이미 변환된 글자(금416,690원(금…원))를 다시 누른 경우: 괄호 앞만 본다
    t = re.sub(r"\(.*\)\s*$", "", t)
    m = _MONEY_RE.match(t)
    if not m:
        if re.search(r"\d\.\d{3}", t):
            return False, "쉼표(,) 대신 마침표(.)가 있어요"
        return False, "숫자만 선택해 주세요 (예: 416690 또는 416,690)"
    raw = m.group(1)
    if "," in raw and not re.fullmatch(r"[0-9]{1,3}(,[0-9]{3})+", raw):
        return False, "쉼표(,) 위치가 이상해요"
    n = int(raw.replace(",", ""))
    if n <= 0:
        return False, "0원은 변환하지 않아요"
    if n > MAX_MONEY:
        return False, "금액이 너무 커요"
    return True, n


def format_money(n: int, il_before_cheon: bool = True, jeong: bool = False) -> str:
    """416690 → 금416,690원(금사십일만육천육백구십원)"""
    return f"금{n:,}원(금{number_to_korean(n, il_before_cheon)}원{'정' if jeong else ''})"


def convert_money(text: str, il_before_cheon: bool = True, jeong: bool = False):
    ok, v = parse_money(text)
    return (True, format_money(v, il_before_cheon, jeong)) if ok else (False, v)


# ── 날짜 ──────────────────────────────────────────────────
_SEP = r"\s*[-./]\s*"
_DATE_PATTERNS = [
    # 2026-6-10, 2026.6.10, 2026. 6. 10., 2026/6/10
    re.compile(rf"^(?P<y>\d{{4}}){_SEP}(?P<m>\d{{1,2}}){_SEP}(?P<d>\d{{1,2}})\.?$"),
    # 6/10, 6.10, 6. 10.
    re.compile(rf"^(?P<m>\d{{1,2}}){_SEP}(?P<d>\d{{1,2}})\.?$"),
    # 2026년 6월 10일, 6월 10일
    re.compile(r"^(?:(?P<y>\d{4})\s*년\s*)?(?P<m>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일$"),
]


def parse_date(text: str, today: date = None):
    """선택한 글자에서 날짜를 꺼낸다. 연도가 없으면 올해. (성공, date 또는 실패 이유)"""
    today = today or date.today()
    t = (text or "").strip()
    if not t:
        return False, "변환할 날짜를 먼저 선택하세요"
    # 뒤에 붙은 요일 (수) / (수요일) 은 떼고 다시 계산 (틀린 요일 고치기에도 쓸 수 있음)
    t = re.sub(r"\s*\(\s*[월화수목금토일](?:요일)?\s*\)\s*$", "", t)
    for pat in _DATE_PATTERNS:
        m = pat.match(t)
        if m:
            y = int(m.group("y")) if m.groupdict().get("y") else today.year
            try:
                return True, date(y, int(m.group("m")), int(m.group("d")))
            except ValueError:
                return False, "없는 날짜예요 (월·일을 확인하세요)"
    return False, "날짜 모양이 아니에요 (예: 6/10, 6.10, 2026-6-10)"


def format_date(d: date) -> str:
    """date(2026,6,10) → 2026. 6. 10.(수)"""
    return f"{d.year}. {d.month}. {d.day}.({WEEKDAYS[d.weekday()]})"


def convert_date(text: str, today: date = None):
    ok, v = parse_date(text, today)
    return (True, format_date(v)) if ok else (False, v)


# ── 메모 속 날짜·시각·교시·금액 찾기 (AI로 공문 쓰기 C단계) ──────────────
# 메모의 '5/11', '5월 11일', '12월 21일~22일', '14시 30분', '5교시', '40700원' 을 공문 형식으로 바꿔 두고,
# AI 에게 "이 글자 그대로" 쓰게 한 뒤 결과에 그대로 있는지 검사한다.
_MEMO_DATE = re.compile(
    r"(?<![\d.\-])(?:(?P<y>\d{4})\s*(?:년\s*|[./-]\s*))?(?P<m>\d{1,2})\s*(?:월\s*|(?(y)[./-]|[./])\s*)"
    r"(?P<d>\d{1,2})(?:\s*일|\.)?(?!\d|,\d)(?:\s*\(\s*[월화수목금토일](?:요일)?\s*\))?")
# 연도가 있을 때만 '-' 를 날짜 구분으로 봄 ('2026-6-10' 은 날짜, '3-5학년' 은 아님)
_MEMO_DAY_ONLY = re.compile(r"\s*[~∼〜]\s*(?P<d>\d{1,2})\s*일")          # '12월 21일~22일' 의 '~22일'
_MEMO_TIME = re.compile(r"(?<!\d)(?P<h>\d{1,2})\s*(?:시\s*(?:(?P<mi>\d{1,2})\s*분)?(?![간작])|:(?P<mm>\d{2}))(?!\d)")
_MEMO_PERIOD = re.compile(r"(?<!\d)(\d{1,2})\s*(?:[~∼〜-]\s*(\d{1,2})\s*)?교시")
_MEMO_MONEY = re.compile(r"(?<![\d.])(?:금\s*)?(\d{1,3}(?:,\d{3})+|\d+)\s*원")
# '10만원', '3만 5천원', '15만 7900원', '1억 2천만 원' 처럼 한글 단위가 섞인 금액
_MEMO_MONEY_KO = re.compile(r"(?<![\d,.])(?:금\s*)?(\d[\d,]*\s*[억만천백십]+(?:\s*\d[\d,]*\s*[억만천백십]*)*)\s*원")
_SMALL = {"십": 10, "백": 100, "천": 1000}
_BIG = {"만": 10 ** 4, "억": 10 ** 8}


def _ko_money(text):
    """'15만 7900' → 157900, '1억 2천만' → 120000000. 못 읽으면 0"""
    total = small = 0
    for num, units in re.findall(r"(\d[\d,]*)\s*([억만천백십]*)", text):
        v, big = int(num.replace(",", "")), None
        for ch in units:
            if ch in _SMALL:
                v *= _SMALL[ch]
            else:
                big = _BIG[ch]
        if big:
            total += (small + v) * big
            small = 0
        else:
            small += v
    return total + small


def guess_year(m, d, today):
    """연도 없는 날짜: 올해. 단 60일 넘게 지난 날이면 내년으로 본다 (12월에 쓰는 '1월 5일')."""
    try:
        day = date(today.year, m, d)
    except ValueError:
        return None
    if (day - today).days < -60:
        try:
            day = date(today.year + 1, m, d)
        except ValueError:
            return None
    return day


def memo_facts(text, today=None, il_before_cheon=True):
    """메모 → {"dates": [date], "date_texts": [공문 날짜], "related": [관련 문서 시행일],
               "times": ["14:30"], "periods": ["5교시"], "money": ["금40,700원(금사만칠백원)"]}
    기간은 '2026. 12. 21.(월) ~ 12. 22.(화)' 처럼 한 글자로 date_texts 에 들어간다.
    문서번호 바로 뒤 날짜('거원중학교-7717 6/29', '-2486(3/9)')는 관련 문서 시행일 → related 에 요일 없이
    (2026-12-09 비교 시험: AI가 관련 문서 날짜를 회의 날짜로 써 버림)."""
    today = today or date.today()
    s = text or ""
    out = {"dates": [], "date_texts": [], "related": [], "times": [], "periods": [], "money": []}
    taken = []                     # 날짜로 쓴 글자 자리 (시각·금액으로 또 읽지 않게)
    prev = None
    matches = list(_MEMO_DATE.finditer(s))
    for i, mt in enumerate(matches):
        y = int(mt.group("y")) if mt.group("y") else None
        mo, dd = int(mt.group("m")), int(mt.group("d"))
        if not (1 <= mo <= 12 and 1 <= dd <= 31):
            continue
        if y:
            try:
                day = date(y, mo, dd)
            except ValueError:
                continue
        else:
            day = guess_year(mo, dd, today)
            if day is None:
                continue
        between = s[matches[i - 1].end():mt.start()] if i else ""
        is_end = prev is not None and re.fullmatch(r"\s*[~∼〜-]\s*", between)
        if is_end and y is None and day < prev:
            day = day.replace(year=prev.year + 1)           # '12. 30.~1. 2.' 해 넘김
        taken.append((mt.start(), mt.end()))
        if not is_end and re.search(r"-\s*\d{2,6}\s*\(?\s*$", s[max(0, mt.start() - 12):mt.start()]):
            out["related"].append(f"{day.year}. {day.month}. {day.day}.")     # 관련 문서 시행일
            out["dates"].append(day)
            prev = None
            continue
        if is_end:                                          # 기간: 앞 날짜와 한 글자로
            out["date_texts"][-1] += " ~ " + (f"{day.month}. {day.day}.({WEEKDAYS[day.weekday()]})"
                                              if day.year == prev.year else format_date(day))
        else:
            out["date_texts"].append(format_date(day))
            # '12월 21일~22일'
            mday = _MEMO_DAY_ONLY.match(s, mt.end())
            if mday:
                try:
                    end = date(day.year, day.month, int(mday.group("d")))
                    out["date_texts"][-1] += f" ~ {end.month}. {end.day}.({WEEKDAYS[end.weekday()]})"
                    out["dates"].append(end)
                    taken.append((mday.start(), mday.end()))
                except ValueError:
                    pass
        out["dates"].append(day)
        prev = day

    def free(a, b):
        return not any(a < e and b > st for st, e in taken)

    for mt in _MEMO_TIME.finditer(s):
        if not free(mt.start(), mt.end()):
            continue
        h = int(mt.group("h"))
        mi = int(mt.group("mm") or mt.group("mi") or 0)
        if h <= 24 and mi < 60:
            t = f"{h:02d}:{mi:02d}"
            if t not in out["times"]:
                out["times"].append(t)
    for mt in _MEMO_PERIOD.finditer(s):
        t = f"{mt.group(1)}~{mt.group(2)}교시" if mt.group(2) else f"{mt.group(1)}교시"
        if t not in out["periods"]:
            out["periods"].append(t)
    ko_spans = []
    for mt in _MEMO_MONEY_KO.finditer(s):
        n = _ko_money(mt.group(1))
        if 0 < n <= MAX_MONEY:
            ko_spans.append((mt.start(), mt.end()))
            t = format_money(n, il_before_cheon)
            if t not in out["money"]:
                out["money"].append(t)
    for mt in _MEMO_MONEY.finditer(s):
        if any(a <= mt.start() < b for a, b in ko_spans):
            continue
        raw = mt.group(1)
        if "," in raw and not re.fullmatch(r"\d{1,3}(,\d{3})+", raw):
            continue
        n = int(raw.replace(",", ""))
        if n > 0:
            t = format_money(n, il_before_cheon)
            if t not in out["money"]:
                out["money"].append(t)
    return out


_RESULT_DATE = re.compile(r"(?P<y>\d{4})\.\s(?P<m>\d{1,2})\.\s(?P<d>\d{1,2})\.\((?P<w>[월화수목금토일])\)")


def wrong_weekdays(text):
    """글 속 '2026. 5. 11.(월)' 꼴 날짜의 요일이 틀린 것들 → ['2026. 5. 12.(월) → (화)']"""
    bad = []
    for mt in _RESULT_DATE.finditer(text or ""):
        try:
            day = date(int(mt.group("y")), int(mt.group("m")), int(mt.group("d")))
        except ValueError:
            bad.append(f"{mt.group(0)} → 없는 날짜")
            continue
        if WEEKDAYS[day.weekday()] != mt.group("w"):
            bad.append(f"{mt.group(0)} → ({WEEKDAYS[day.weekday()]})")
    return bad
