"""AI 답 정리 (테스트: tests/test_ai.py).

- parse_json   : 코드 블록(```json)·생각 과정(<think>)을 걷어내고 JSON 하나를 읽는다
- strip_foreign: 한자·일본어를 지운다. 공문 줄의 앞 들여쓰기와 '  끝.' 앞 2칸 공백은 건드리지 않는다
(품의 쪽 core.clean_text 는 공백을 한 칸으로 줄여서 공문에 쓰면 들여쓰기가 망가진다 → 공문은 strip_foreign)
"""
import json
import re

# 한자·일본어(히라가나/가타카나) 글자 범위
FOREIGN = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿]+")

# 자주 섞여 나오는 한자 낱말은 지우지 않고 한글로 바꾼다
_COMMON = {
    "表示": "표시", "確認": "확인", "金額": "금액", "合計": "합계", "實施": "실시", "実施": "실시",
    "計劃": "계획", "計画": "계획", "參考": "참고", "参考": "참고", "敎育": "교육", "教育": "교육",
    "學校": "학교", "学校": "학교", "開催": "개최", "報告": "보고", "提出": "제출", "關聯": "관련",
    "関連": "관련", "對象": "대상", "対象": "대상", "日時": "일시", "場所": "장소", "內容": "내용",
    "内容": "내용",
}


class ParseError(Exception):
    pass


def parse_json(text):
    """AI 답 글자 → dict. 읽지 못하면 ParseError (앞부분 300자를 함께 알려 줌)."""
    text = (text or "").strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()   # 생각 과정을 출력하는 모델 대비
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ParseError("AI가 정해진 형식(JSON)으로 답하지 않았어요.\n\n" + text[:300])
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        raise ParseError("AI 답을 읽지 못했어요.\n\n" + text[:300]) from None
    if not isinstance(data, dict):
        raise ParseError("AI 답의 모양이 달라요.\n\n" + text[:300])
    return data


def strip_foreign(text) -> str:
    """'일시に 2026. 5. 11.' → '일시 2026. 5. 11.'  /  '  가. 表示 내용' → '  가. 표시 내용'
    앞 들여쓰기와 낱말 사이 공백은 그대로 두고, 지운 자리 때문에 생긴 공백만 정리한다."""
    s = str(text or "")
    for k, v in _COMMON.items():
        s = s.replace(k, v)
    if not FOREIGN.search(s):
        return s
    s = FOREIGN.sub("\x00", s)
    s = re.sub(r"(?<=\S)\x00+(?=\S)", " ", s)      # 글자 사이에 끼어 있었으면 → 공백 한 칸
    s = re.sub(r"(?<=\S) \x00+(?= )", "", s)       # '가 ○ 나' 꼴 → '가 나'
    s = re.sub(r"(?<!\S)\x00+ ?", "", s)            # 줄 앞·공백 뒤 → 뒤 공백 한 칸과 함께 지움 (들여쓰기는 그대로)
    s = s.replace("\x00", "")
    return s.rstrip() if s.strip() else ""


def has_foreign(text) -> bool:
    return bool(FOREIGN.search(str(text or "")))
