"""공문 본문 틀 (data/gongmun_templates.json) 읽기·채우기. 복사는 gongmun_page.py 가 한다.

기안기에는 글자만(to_text) 넘긴다. HTML 까지 넣으면 기안기가 다른 글꼴로 읽을 수 있다.
to_html 은 웹 편집기에 붙여야 할 때를 위해 남겨 둔 것으로 지금은 쓰지 않는다.
"""
import datetime
import html
import json
import os
import re
import sys
from dataclasses import dataclass

from excel_out import resource_path

FILE_NAME = "gongmun_templates.json"


def default_path():
    """exe 옆에 사용자가 고친 틀 파일이 있으면 그것을, 없으면 프로그램 안에 든 파일을 쓴다."""
    if getattr(sys, "frozen", False):
        own = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), FILE_NAME)
        if os.path.exists(own):
            return own
    return resource_path("data", FILE_NAME)


@dataclass
class Template:
    name: str
    lines: list
    tip: str = ""


def school_year(today=None):
    """학년도: 3월 1일에 시작한다 → 1~2월이면 지난해, 3~12월이면 올해."""
    d = today or datetime.date.today()
    return d.year if d.month >= 3 else d.year - 1


def fill_years(text, today=None):
    """{올해} → 그날의 연도, {학년도} → 그날이 속한 학년도."""
    d = today or datetime.date.today()
    return text.replace("{올해}", str(d.year)).replace("{학년도}", str(school_year(d)))


def align_attach(lines):
    """붙임 둘째 줄부터를 첫 줄의 '1.' 자리에 맞춘다.

    '붙임  '은 한글 2글자 + 공백 2칸이다. 보통 공백 6칸은 굴림체처럼 폭이 일정한 글꼴에서만 같은 너비라서,
    한글과 너비가 같은 전각 공백(U+3000) 2칸 + 공백 2칸으로 바꾼다."""
    out, in_attach = [], False
    for line in lines:
        if line.startswith("붙임"):
            in_attach = True
        elif in_attach and line.startswith(" " * 6):
            line = "\u3000\u3000  " + line[6:]
        out.append(line)
    return out


def fill(tpl, today=None):
    """틀의 줄 목록에서 {올해}·{학년도} 를 바꾸고 붙임 줄을 맞춘 줄 목록."""
    return align_attach([fill_years(line, today) for line in tpl.lines])


def to_text(lines):
    """클립보드용 일반 글자 (윈도우 줄바꿈)."""
    return "\r\n".join(lines)


def _keep_spaces(line):
    esc = html.escape(line, quote=False)
    lead = len(esc) - len(esc.lstrip(" "))
    body = esc[lead:]
    # 글 중간의 2칸 이상 공백: 마지막 하나만 보통 공백(줄바꿈 가능), 나머지는 &nbsp;
    body = re.sub(r" {2,}", lambda m: "&nbsp;" * (len(m.group()) - 1) + " ", body)
    return "&nbsp;" * lead + body


def to_html(lines):
    """웹 편집기용 HTML. 한 줄 = 한 문단, 빈 줄은 빈 문단."""
    paras = [f"<p>{_keep_spaces(l) if l else '<br>'}</p>" for l in lines]
    return "<html><body>" + "".join(paras) + "</body></html>"


def _parse(raw):
    if not isinstance(raw, dict):
        raise ValueError(f"틀 '{raw}' 모양이 이상함")
    name = str(raw.get("이름", "")).strip()
    if not name:
        raise ValueError("틀에 '이름'이 없음")
    lines = raw.get("본문")
    if not isinstance(lines, list) or not lines or not all(isinstance(l, str) for l in lines):
        raise ValueError(f"'{name}': 본문은 글자 줄의 목록이어야 함")
    if not any(l.strip() for l in lines):
        raise ValueError(f"'{name}': 본문이 비어 있음")
    return Template(name, [l.rstrip() for l in lines], str(raw.get("설명", "")))


def load(path=None):
    """(틀 목록, 문제 목록). 망가진 틀은 빼고 나머지만 돌려준다."""
    try:
        path = path or default_path()
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return [], [f"공문 틀 파일이 없음: {path}"]
    except (OSError, ValueError) as e:
        return [], [f"공문 틀 파일을 못 읽음: {e}"]
    # 메모장으로 고치다 모양이 틀어져도 프로그램은 켜지도록
    if not isinstance(data, dict) or not isinstance(data.get("틀", []), list):
        return [], ["공문 틀 파일 모양이 이상함 ('틀' 목록을 찾지 못함)"]
    out, problems = [], []
    for raw in data.get("틀", []):
        try:
            out.append(_parse(raw))
        except ValueError as e:
            problems.append(f"틀 건너뜀: {e}")
    return out, problems
