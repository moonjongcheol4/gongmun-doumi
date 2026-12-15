"""AI로 공문 본문 쓰기: 지시문 만들기 + 답 검사·정리 (테스트: tests/test_ai_writer.py).

흐름
  1. prepare : 메모의 날짜·시각·교시·금액을 프로그램이 먼저 공문 형식으로 바꿔(convert.memo_facts)
               "이 글자 그대로"라는 지시와 함께 보낸다
  2. make_check : AI 답에 그 글자가 없거나 연도가 바뀌었으면 그 답은 버리고 다음 모델·회사로
  3. tidy  : 한자 거르기, 조사 '을(를)' 고르기, 틀린 요일 고치기, '붙임' 앞 빈 줄·번호·줄 맞춤, '  끝.' 붙이기,
             번호·형식 검사(gongmun_check) 결과와 남은 ○○ 개수를 '확인할 곳'으로
"""
import datetime
import re

import convert
import gongmun
import gongmun_check
from ai_client import AIError
from ai_text import strip_foreign

WEEKDAYS = "월화수목금토일"

PROMPT = """너는 한국 중학교 교사가 K-에듀파인 기안기에 쓰는 공문(기안문) 본문의 빈칸을 채우는 도우미다.
아래 [틀]의 ○○ 자리를, [메모]와 첨부한 관련 공문 사진(있으면)에 있는 정보로 채운다.

[오늘] {today} / 학년도: {school_year}학년도

[틀]
{template}

[메모]
{memo}

[반드시 지킬 규칙]
1. 틀의 줄 구조·번호 체계(1. → 가. → 1) → 가))·들여쓰기(한 단계마다 앞에 공백 2칸)를 그대로 둔다.
   틀의 줄은 지우지 않는다. 메모에 틀에 없는 정보(강사, 진행 방식, 준비물 등)가 있으면 같은 단계에 같은 형식으로 줄을 더하고
   번호를 이어 붙인다(가. 나. 다. … 순서가 끊기거나 겹치지 않게).
   메모에 있는 정보(날짜, 대상, 인원, 금액·비용, 사람, 번호 등)는 하나도 빠뜨리지 말고 알맞은 줄에 쓴다.
   비용·금액은 '금액:' 줄로 쓴다. 사안번호·접수번호는 관련 문서가 아니니 본문 줄(예: '사안번호: …')로 쓴다.
   틀에 ' / '로 나열된 것(방법 등)은 메모에 맞는 것만 남기고, 메모에 없으면 그대로 둔다.
2. ○○ 자리만 채운다. 메모나 사진에 없는 값(문서번호, 날짜, 시간, 장소, 인원, 금액, 사람 이름, 기관·부서 이름)은
   절대 지어내지 말고 ○○를 그대로 남긴다. 그럴듯하게 짐작해서 채우지 않는다.
3. 관련 문서는 '발신 기관 부서-문서번호(시행일)' 꼴이고, 시행일에는 요일을 붙이지 않는다.
   예: 송파구보건소 건강증진과-6085(2026. 4. 28.), 서울특별시교육청 민주시민교육과-528(2026. 1. 13.), 거원중학교-3269(2026. 3. 24.)
   메모·사진에 관련 문서가 없으면 틀에 적힌 그대로(예: '학교교육계획' 또는 ○○ 자리) 둔다.
   메모·사진에 관련 문서가 있는데 틀에 '관련' 줄이 없으면 맨 앞에 '1. 관련: …' 줄을 더하고 뒤 줄 번호를 하나씩 민다.
   관련 문서의 시행일은 그 문서가 나온 날일 뿐이니 행사·회의 날짜(일시)로 쓰지 않는다.
4. 날짜는 '2026. 5. 11.(월)', 기간은 '2026. 4. 13.(월) ~ 4. 24.(금)', 시간은 '15:30' 또는 '15:30~16:20'.
   메모에 시간 대신 교시가 있으면 시간 자리에 교시를 쓴다(예: '가. 일시: 2026. 5. 11.(월) 5교시').
5. 금액은 '금416,690원(금사십일만육천육백구십원)' 꼴.
6. 붙임: 메모·사진에 붙임 파일 이름이 있으면 그것으로 쓰고, 없으면 틀의 ○○를 둔다.
   하나면 '붙임  ○○ 1부.  끝.'(붙임 뒤 공백 2칸, 끝. 앞 공백 2칸).
   여러 개면 첫 줄 '붙임  1. ○○ 1부.', 다음 줄부터 '      2. ○○ 1부.'(공백 6칸), 마지막 줄 끝에만 '  끝.'.
   붙임 번호는 언제나 1. 2. 3. 으로 쓰고(가. 나. 는 쓰지 않는다), 부수는 '1부.'로 쓴다.
   본문과 붙임 사이에는 빈 줄("") 하나를 둔다.
7. 학교 공문 말투(~하고자 합니다. / ~을 붙임과 같이 보고합니다.)로 쓴다. '을(를)'·'이(가)'·'와(과)' 같은 괄호 조사는
   앞 글자 받침에 맞게 하나만 쓴다. 한글로만 쓴다. 한자·일본어·중국어를 절대 섞지 않는다.
8. 공문 제목도 하나 추천한다(40자 이내, 예: '{school_year}학년도 흡연예방교육 실시 계획').
9. unsure 에는 메모·사진에서 흐리거나 애매했던 것만 3개 이하로 짧게 적는다. 없으면 빈 목록.
{facts}
[출력] 아래 JSON 하나만 출력한다. lines는 본문 한 줄씩(들여쓰기 공백 포함, 빈 줄은 "").
{{"title": "제목", "lines": ["1. 관련: …", "2. …", "  가. …", "", "붙임  … 1부.  끝."], "unsure": []}}
"""

NO_MEMO = "(메모 없음 — 첨부한 사진에서 정보를 읽는다)"
IMAGE_NOTE = "\n[사진] 관련 공문을 캡처한 사진 {n}장을 첨부했다. 사진의 발신 기관·부서·문서번호·시행일·행사 내용을 읽어 쓴다.\n"
FACTS_NOTE = ("10. 메모의 날짜·시간·교시·금액은 프로그램이 공문 형식으로 바꿔 두었다. 아래 글자를 한 글자도 바꾸지 말고 그대로 쓴다"
              "(관련 문서 시행일은 관련 줄에만 요일 없이 쓴다):\n    {items}\n")


def today_text(today=None):
    d = today or datetime.date.today()
    return f"{d.year}. {d.month}. {d.day}.({WEEKDAYS[d.weekday()]})"


def _fact_items(facts):
    items = facts["date_texts"] + facts["times"] + facts["periods"] + facts["money"]
    return items + [f"관련 문서 시행일 ({d})" for d in facts.get("related", [])]


def prepare(tpl, memo, image_count=0, today=None, il_before_cheon=True):
    """고른 틀 + 메모 + 사진 장수 → (AI에게 보낼 글, 메모에서 찾은 날짜·금액)"""
    today = today or datetime.date.today()
    memo = (memo or "").strip()
    facts = convert.memo_facts(memo, today, il_before_cheon)
    items = _fact_items(facts)
    prompt = PROMPT.format(today=today_text(today), school_year=gongmun.school_year(today),
                           template="\n".join(gongmun.fill_years(l, today) for l in tpl.lines), memo=memo or NO_MEMO,
                           facts=FACTS_NOTE.format(items=" / ".join(items)) if items else "")
    if image_count:
        prompt += IMAGE_NOTE.format(n=image_count)
    facts["need_related"] = any(re.match(r"\s*1\.\s*관련", l) for l in tpl.lines)   # 틀 모양 검사용
    facts["has_memo"] = bool(memo or image_count)
    return prompt, facts


def build_prompt(tpl, memo, image_count=0, today=None):
    return prepare(tpl, memo, image_count, today)[0]


def _lines_of(data):
    lines = data.get("lines")
    if isinstance(lines, str):
        lines = lines.replace("\\n", "\n").split("\n")
    return lines


def missing_facts(text, facts):
    """AI 답에서 빠지거나 바뀐 날짜·시간·교시·금액 목록."""
    miss = []
    for d in facts.get("dates", []):
        if not re.search(rf"(?<!\d){d.month}\. {d.day}\.", text):
            miss.append(f"{d.month}. {d.day}.")
        elif re.search(rf"(?<!\d)(?!{d.year})\d{{4}}\. {d.month}\. {d.day}\.", text) and \
                not re.search(rf"{d.year}\. {d.month}\. {d.day}\.", text):
            miss.append(f"{d.year}. {d.month}. {d.day}.(연도)")
    for t in facts.get("times", []):
        h, mi = t.split(":")
        if t not in text and f"{int(h)}:{mi}" not in text:
            miss.append(t)
    miss += [p for p in facts.get("periods", []) if p not in text]
    miss += [m for m in facts.get("money", []) if m not in text]
    return miss


def make_check(facts):
    """client.ask 에 넘길 검사 함수. 쓸 수 없는 답이면 AIError(422) → 다음 모델·회사로."""
    def check(data):
        lines = _lines_of(data)
        if not isinstance(lines, list) or not any(str(l).strip() for l in lines):
            raise AIError("AI 답에 본문 줄이 없어요.", 422)
        miss = missing_facts("\n".join(str(l) for l in lines), facts)
        if miss:
            raise AIError("AI가 날짜·금액을 바꿔 써서 쓰지 않았어요. (" + ", ".join(miss) + ")", 422)
        bad = shape_problems([str(l) for l in lines], facts)
        if bad:
            raise AIError("AI가 틀 모양을 지키지 않아 쓰지 않았어요. (" + ", ".join(bad) + ")", 422)
    return check


_UNFILLED_SUBJECT = re.compile(r"○○○○\s*(을\(를\)|이\(가\)|와\(과\)|을|를|이|가)\s")
_NO_NUMBER = re.compile(r"^[가-힣A-Za-z][^.:]{0,14}:\s")       # '사안번호: …' 처럼 번호 없이 맨 앞에 붙은 줄


def shape_problems(lines, facts):
    """2026-12-09 반복 시험에서 나온 실수: 주제(○○○○을(를))를 안 채움, 관련 줄을 지움, 번호 없는 줄.
    이런 답은 버리고 다시 묻는다."""
    out = []
    body = [l for l in lines if l.strip() and not l.lstrip().startswith("붙임")]
    if facts.get("has_memo") and any(_UNFILLED_SUBJECT.search(l) for l in body):
        out.append("주제를 안 채움")
    if facts.get("need_related") and not any("관련" in l for l in body[:2]):
        out.append("관련 줄을 지움")
    if any(_NO_NUMBER.match(l) for l in body):
        out.append("번호 없는 줄")
    return out


def check_answer(data):
    make_check({})(data)


def fix_weekdays(line):
    """'2026. 5. 12.(월)' → '2026. 5. 12.(화)' (AI가 요일을 잘못 계산한 경우)"""
    def fix(m):
        try:
            d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return m.group(0)
        return f"{m.group(1)}. {m.group(2)}. {m.group(3)}.({WEEKDAYS[d.weekday()]})"
    return re.sub(r"(\d{4})\. (\d{1,2})\. (\d{1,2})\.\([월화수목금토일]\)", fix, line)


def tidy(data, image_count=0):
    """AI 답 → {"title", "lines", "notes"(확인할 곳 안내 목록)}"""
    out = [fix_weekdays(strip_foreign(str(l).replace("\t", "  ").rstrip())) for l in (_lines_of(data) or [])]
    while out and not out[-1].strip():      # 끝의 빈 줄
        out.pop()
    while out and not out[0].strip():
        out.pop(0)
    if out and not re.search(r"끝\.\s*$", out[-1]):
        out[-1] = out[-1].rstrip() + "  끝."
    elif out:                                # '끝.' 앞 공백을 2칸으로
        out[-1] = re.sub(r"(\S)\s*끝\.\s*$", r"\1  끝.", out[-1])
    out = gongmun.align_attach(gongmun_check.fix_attach(gongmun_check.fix_text(out)))
    title = gongmun_check.fix_particles(strip_foreign(str(data.get("title") or "").strip()))[:60]

    notes = []
    blanks = sum(len(re.findall(r"○+", l)) for l in out)
    if blanks:
        notes.append(f"○○ {blanks}곳을 채워 주세요")
    notes += gongmun_check.check(out)
    for u in (data.get("unsure") or [])[:3]:
        u = strip_foreign(str(u)).strip()
        if u:
            notes.append(u[:80])
    if image_count:
        notes.append("사진에서 읽은 문서번호·날짜는 원본과 꼭 비교하세요")
    return {"title": title, "lines": out, "notes": notes}
