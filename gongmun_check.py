"""공문 본문 점검 (한글 없이 테스트: tests/test_gongmun_check.py).

AI로 공문 쓰기(2차 K) 결과 검사에 쓰고, 나중에 2차 '공문 점검' 기능에서도 그대로 쓴다.
검사 항목은 공문틀_분석.md '실제 문서에서 발견한 실수'에서 왔다.
  - 번호 중복(가. 나. 나.), 건너뜀(다. 다음 마.), 오타(대.)
  - 금액 쉼표 자리에 마침표(금40.700원), 날짜 띄어쓰기 섞임(2026.4.30.), 틀린 요일
  - 마지막 '  끝.' 빠짐
그리고 AI 답 다듬기에 쓰는 fix_text(조사 '을(를)' 고르기, '붙임' 앞 빈 줄)
"""
import re

from convert import wrong_weekdays

KOR = "가나다라마바사아자차카타파하"
# 단계: 1. → 가. → 1) → 가)
_MARKERS = [
    (0, re.compile(r"^(?P<ind>\s*)(?P<n>\d{1,2})\.\s")),
    (1, re.compile(r"^(?P<ind>\s*)(?P<n>[가-힣])\.\s")),
    (2, re.compile(r"^(?P<ind>\s*)(?P<n>\d{1,2})\)\s")),
    (3, re.compile(r"^(?P<ind>\s*)(?P<n>[가-힣])\)\s")),
]
_ATTACH = re.compile(r"^붙임\s+(?P<n>\d{1,2}|[가-하])[.)]\s")
_ATTACH_MORE = re.compile(r"^\s+(?P<n>\d{1,2}|[가-하])[.)]\s")


def _index(n):
    """'3' → 3, '다' → 3, 순서 글자가 아니면 None"""
    if n.isdigit():
        return int(n)
    return KOR.index(n) + 1 if n in KOR else None


def _name(n, level):
    return f"{n}." if level in (0, 1) else f"{n})"


def check_numbering(lines):
    """번호 문제 목록 (사람이 읽을 문장)."""
    problems = []
    last = {}                                 # 단계 → 마지막 번호(정수)
    in_attach = False
    attach_last = None
    for raw in lines:
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("붙임"):
            in_attach = True
            m = _ATTACH.match(line)
            attach_last = _index(m.group("n")) if m else None
            if m and not m.group("n").isdigit():
                problems.append("붙임 번호는 1. 2. 3.으로 써요")
            continue
        if in_attach:
            m = _ATTACH_MORE.match(line)
            if m and attach_last is not None:
                i = _index(m.group("n"))
                if i is not None and i != attach_last + 1:
                    problems.append(f"붙임 번호가 이상해요: {m.group('n')}")
                attach_last = i
            continue
        for level, pat in _MARKERS:
            m = pat.match(line)
            if not m:
                continue
            n = m.group("n")
            i = _index(n)
            if i is None:                     # '대.' 처럼 순서에 없는 글자
                problems.append(f"번호 오타 같아요: '{_name(n, level)}'")
                break
            prev = last.get(level)
            if prev is None:
                if i != 1:
                    problems.append(f"번호가 {_name(KOR[0] if level in (1, 3) else '1', level)}로 시작하지 않아요: "
                                    f"'{_name(n, level)}'")
            elif i == prev:
                problems.append(f"번호 중복: '{_name(n, level)}'가 두 번 나와요")
            elif i > prev + 1:
                problems.append(f"번호 건너뜀: '{_name(n, level)}' 앞 번호가 빠졌어요")
            elif i < prev:
                problems.append(f"번호 순서가 거꾸로예요: '{_name(n, level)}'")
            last[level] = i
            for lower in range(level + 1, 4):  # 윗단계가 바뀌면 아랫단계는 새로 시작
                last.pop(lower, None)
            break
    return problems


def check_formats(lines):
    """금액·날짜 모양, 마지막 '끝.' 문제 목록."""
    text = "\n".join(lines)
    problems = []
    for m in re.finditer(r"금\s*\d{1,3}(?:\.\d{3})+\s*원", text):
        problems.append(f"금액에 쉼표 대신 마침표: '{m.group(0)}'")
    for m in re.finditer(r"(?<!\d)\d{4}\.\d{1,2}\.\d{1,2}\.?", text):
        problems.append(f"날짜 띄어쓰기: '{m.group(0)}' → '2026. 4. 30.' 꼴로")
    for w in wrong_weekdays(text):
        problems.append(f"요일이 틀려요: {w}")
    body = [l for l in lines if l.strip()]
    if body and not re.search(r"\S {2}끝\.$", body[-1].rstrip()):
        problems.append("마지막 줄이 '  끝.'(공백 2칸 + 끝.)으로 끝나지 않아요")
    return problems


def check(lines):
    return check_numbering(lines) + check_formats(lines)


# ── 다듬기 ──────────────────────────────────────────────
def _has_final(ch):
    """한글 글자에 받침이 있는지 (숫자·영문은 받침 있는 것으로 봄: 1을, 3을 …)"""
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    if ch.isdigit():
        return ch not in "2459"          # 이(○), 사, 오, 구 → 를
    return True


_PAIRS = [("을", "를"), ("이", "가"), ("과", "와"), ("은", "는")]


def fix_particles(line):
    """'교육을(를)' → '교육을', '안전교육 를' → '안전교육을', '캠프을' → '캠프를'"""
    for with_final, without in _PAIRS:
        for a, b in ((with_final, without), (without, with_final)):
            def pick(m, wf=with_final, wo=without):
                return m.group(1) + (wf if _has_final(m.group(1)) else wo)
            line = re.sub(rf"([가-힣0-9)\]]){a}\({b}\)", pick, line)
    # 띄어 쓴 조사: '흡연예방교육 를 아래와' → '흡연예방교육을 아래와'
    line = re.sub(r"([가-힣0-9])\s+(을|를)(?=\s)",
                  lambda m: m.group(1) + ("을" if _has_final(m.group(1)) else "를"), line)
    # 받침에 맞지 않는 을/를 (낱말 끝 + 공백 앞만): '캠프을 아래와' → '캠프를 아래와'
    line = re.sub(r"([가-힣])(을|를)(?=\s(?:아래|붙임|다음))",
                  lambda m: m.group(1) + ("을" if _has_final(m.group(1)) else "를"), line)
    return line


_ATTACH_ANY = re.compile(r"^(?P<head>붙임\s+|\s+)(?:\d{1,2}|[가나다라마바사아자차카타파하])[.)]\s+(?P<rest>\S.*)$")


def fix_attach(lines):
    """붙임 번호를 1. 2. 3. 으로 다시 매긴다 (가. 나. 도 바꿈). 하나뿐이면 번호를 쓰지 않는다."""
    start = next((i for i, l in enumerate(lines) if l.startswith("붙임")), None)
    if start is None:
        return list(lines)
    out, rows = list(lines), []
    for i in range(start, len(lines)):
        m = _ATTACH_ANY.match(lines[i])
        if m:
            rows.append((i, m.group("rest")))
    if not rows or rows[0][0] != start:          # 첫 줄에 번호가 없으면 어디부터인지 알 수 없어 그대로 둔다
        return out
    if len(rows) == 1:
        out[start] = "붙임  " + rows[0][1]
        return out
    for n, (i, rest) in enumerate(rows, 1):
        out[i] = ("붙임  " if n == 1 else " " * 6) + f"{n}. {rest}"
    return out


def fix_text(lines):
    """AI 답 다듬기: 조사 고르기, '붙임' 줄 앞에 빈 줄 하나."""
    out = [fix_particles(l) for l in lines]
    for i, l in enumerate(out):
        if l.startswith("붙임") and i > 0:
            j = i
            while j > 0 and not out[j - 1].strip():
                j -= 1
            out = out[:j] + [""] + out[i:]
            break
    return out
