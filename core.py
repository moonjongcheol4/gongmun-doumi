"""품목 정리·금액 계산·품의 제목/본문 만들기 (AI를 쓰지 않는 부분)."""
from dataclasses import dataclass, field

import convert


@dataclass
class Row:
    kind: str = "item"          # item(상품) / ship(배송비)
    name: str = ""              # 엑셀 '내용' 칸에 들어갈 이름
    short: str = ""             # 본문 '○○ 외 ○종'에 쓸 짧은 이름
    spec: str = ""
    s2b: str = ""
    qty: int = 1
    unit: str = "개"
    price: int = 0
    store: str = ""

    @property
    def amount(self) -> int:
        return int(self.qty or 0) * int(self.price or 0)


def _int(v, default=0):
    if v is None or v == "":
        return default
    if isinstance(v, (int, float)):
        return int(round(v))
    s = "".join(ch for ch in str(v) if ch.isdigit() or ch == "-")
    try:
        return int(s)
    except ValueError:
        return default


import re

# 한자·일본어(히라가나/가타카나) 글자 범위
_FOREIGN = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")


def clean_text(text) -> str:
    """AI가 한국어 설명에 섞어 쓴 한자·일본어를 지운다 (예: '이미지に表示되지' → '이미지 표시되지')."""
    s = str(text or "").strip()
    common = {"表示": "표시", "確認": "확인", "金額": "금액", "合計": "합계", "商品": "상품", "注文": "주문"}
    for k, v in common.items():
        s = s.replace(k, v)
    s = _FOREIGN.sub(" ", s)
    return re.sub(r"\s{2,}", " ", s).strip()


@dataclass
class ParseResult:
    rows: list = field(default_factory=list)
    mall: str = ""
    warnings: list = field(default_factory=list)


def build_rows(ai: dict, shipping_mode="after", name_mode="short", shipping_unit="식") -> ParseResult:
    """AI가 준 JSON을 엑셀 행 목록으로 바꾸고, 합계를 확인해 경고를 만든다."""
    out = ParseResult(mall=str(ai.get("mall") or "").strip())
    out.warnings += [clean_text(w) for w in (ai.get("warnings") or []) if clean_text(w)]
    for ex in ai.get("excluded") or []:
        if isinstance(ex, dict) and str(ex.get("name") or "").strip():
            reason = clean_text(ex.get("reason"))
            if any(k in (reason + str(ex.get("name"))) for k in ("추천", "광고", "최저가")):
                continue      # 쇼핑몰 추천·광고 상품은 원래 빼는 것이라 알릴 필요 없음
            out.warnings.append(f"빼낸 상품: {ex['name']}" + (f" ({reason})" if reason else "")
                                + " → 사야 하는 물건이면 [+ 줄 추가]로 넣어 주세요.")
    bottom_shipping = 0
    computed_total = 0

    for store in ai.get("stores") or []:
        sname = str(store.get("store") or "").strip()
        store_rows = []
        for it in store.get("items") or []:
            qty = max(_int(it.get("quantity"), 1), 1)
            line_total = _int(it.get("line_total"), None) if it.get("line_total") is not None else None
            unit_price = _int(it.get("unit_price"), None) if it.get("unit_price") is not None else None
            original = str(it.get("name_original") or "").strip()
            short = str(it.get("name_short") or "").strip() or original
            base_short = short                 # 개요의 '○○ 외 ○종'에는 옵션 없이 씀
            option = clean_text(it.get("option"))
            if option:      # 같은 상품이 옵션별로 여러 줄일 때만 이름 뒤에 괄호로 구분
                short = f"{short} ({option})"
                original = f"{original} ({option})" if original else short
            if line_total is not None:
                if line_total % qty == 0:
                    price = line_total // qty
                else:
                    price = unit_price if unit_price is not None else round(line_total / qty)
                    out.warnings.append(
                        f"'{short}' 금액({line_total:,}원)이 수량({qty})으로 딱 나눠지지 않아 단가를 {price:,}원으로 넣었습니다. 확인해 주세요.")
            elif unit_price is not None:
                price = unit_price
            else:
                price = 0
                out.warnings.append(f"'{short}'의 가격을 읽지 못했습니다. 직접 입력해 주세요.")
            if _FOREIGN.search(short):
                out.warnings.append(f"'{short}' 이름에 한자·일본어가 섞여 있습니다. 품명을 확인해 주세요.")
            store_rows.append(Row(
                kind="item",
                name=short if name_mode == "short" else (original or short),
                short=base_short,
                spec="",                     # 규격 칸은 비워 둠 (필요하면 표에서 직접 입력)
                s2b=str(it.get("s2b_no") or "").strip(),
                qty=qty,
                unit=str(it.get("unit") or "개").strip() or "개",
                price=price,
                store=sname,
            ))

        fee = _int(store.get("shipping_fee"), 0)
        items_sum = sum(r.amount for r in store_rows)
        computed_total += items_sum + fee

        shown = store.get("store_total_shown")
        if shown not in (None, "") and store_rows:
            shown = _int(shown)
            if shown not in (items_sum + fee, items_sum):
                out.warnings.append(
                    f"[{sname or '업체'}] 화면의 주문금액 {shown:,}원과 계산한 금액 {items_sum + fee:,}원이 다릅니다. 가격을 확인해 주세요.")

        out.rows += store_rows
        if fee > 0 and store_rows:
            label = store_rows[0].short if len(store_rows) == 1 else f"{store_rows[0].short} 외"
            if shipping_mode == "after":
                out.rows.append(Row(kind="ship", name=f"배송비({label})", short="배송비",
                                    qty=1, unit=shipping_unit, price=fee, store=sname))
            elif shipping_mode == "bottom":
                bottom_shipping += fee

    if shipping_mode == "bottom" and bottom_shipping > 0:
        out.rows.append(Row(kind="ship", name="배송비", short="배송비", qty=1,
                            unit=shipping_unit, price=bottom_shipping))

    gshown = ai.get("grand_total_shown")
    if gshown not in (None, "") and out.rows:
        gshown = _int(gshown)
        if gshown != computed_total:
            out.warnings.append(
                f"화면의 총 결제금액 {gshown:,}원과 계산한 합계 {computed_total:,}원이 다릅니다. 빠진 상품이나 가격을 확인해 주세요.")
    if not out.rows:
        out.warnings.append("사진에서 상품을 찾지 못했습니다. 장바구니가 잘 보이게 다시 캡처해 주세요.")
    return out


def mismatch_count(ai: dict) -> int:
    """AI가 읽은 상품 금액이 화면의 업체별·전체 합계와 몇 군데나 안 맞는지 센다 (적을수록 믿을 만함)."""
    bad, total = 0, 0
    for st in ai.get("stores") or []:
        s = 0
        for it in st.get("items") or []:
            lt = it.get("line_total")
            s += _int(lt, 0) if lt not in (None, "") else _int(it.get("unit_price"), 0) * max(_int(it.get("quantity"), 1), 1)
        fee = _int(st.get("shipping_fee"), 0)
        total += s + fee
        shown = st.get("store_total_shown")
        if shown not in (None, "") and _int(shown) not in (s + fee, s):
            bad += 1
    g = ai.get("grand_total_shown")
    if g not in (None, "") and _int(g) != total:
        bad += 1
    return bad


def total_of(rows) -> int:
    return sum(r.amount for r in rows)


def item_summary(rows, count_word="종") -> str:
    items = [r for r in rows if r.kind == "item"]
    if not items:
        return ""
    first = items[0].short or items[0].name
    if len(items) == 1:
        return first
    return f"{first} 외 {len(items) - 1}{count_word}"


def make_title(business: str) -> str:
    business = (business or "").strip().rstrip(".")
    b = (business or "").strip()
    if not b:
        return "물품 구입"
    if any(w in b for w in ("구입", "구매", "품의")):
        return b
    return f"{b} 물품 구입"


def budget_text(rows) -> str:
    return convert.format_money(total_of(rows))


def make_body(rows, purpose="", use_date="", store="", related="학교교육계획", count_word="종",
              attach="지출(지급)품의서 1부.") -> str:
    """AI 없이 만드는 기본 틀"""
    business = purpose
    lines = []
    n = 1
    if related.strip():
        lines.append(f"{n}. 관련: {related.strip()}")
        n += 1
    b = (business or "").strip()
    if b:
        for w in (" 물품 구입", " 물품구입", " 구입", " 구매"):
            if b.endswith(w):
                b = b[: -len(w)]
                break
        lines.append(f"{n}. {b} 관련 물품을 아래와 같이 구입하고자 합니다.")
    else:
        lines.append(f"{n}. 필요한 물품을 아래와 같이 구입하고자 합니다.")
    marks = iter("가나다라마바")
    lines.append(f"  {next(marks)}. 내역: {item_summary(rows, count_word)}")
    lines.append(f"  {next(marks)}. 용도: {(purpose or '').strip()}")
    if (use_date or "").strip():
        lines.append(f"  {next(marks)}. 사용 일자: {format_date(use_date)}")
    lines.append(f"  {next(marks)}. 소요예산: {budget_text(rows)}")
    m = (store or "").strip()
    lines.append(f"  {next(marks)}. 구매방법: {m + ' ' if m else ''}인터넷 구매")
    lines.append("")
    tail = (attach or "").strip()
    lines.append(f"붙임  {tail}  끝." if tail else "끝.")
    return "\n".join(lines)


def edufine_bytes(text: str) -> int:
    """에듀파인 글자 수 계산과 같은 방식(UTF-8 바이트)."""
    return len((text or "").replace("\r\n", "\n").encode("utf-8"))


# ------------------------------------------------------------------
# 날짜를 공문 형식으로: '12월 21일' → '2026. 12. 21.(월)'
# ------------------------------------------------------------------
_DATE_RE = re.compile(
    r"(?:(?P<y>\d{4})\s*(?:년|[./-])\s*)?(?P<m>\d{1,2})\s*(?:월|[./-])\s*(?P<d>\d{1,2})\s*(?:일|\.)?"
    r"(?:\s*\(\s*[월화수목금토일]\s*\))?")


def format_date(text, today=None) -> str:
    """사용 날짜를 공문 날짜 형식으로 바꾼다. 날짜가 아닌 말('2학기 중')은 그대로 둔다."""
    import datetime as dt
    s = (text or "").strip()
    if not s:
        return ""
    today = today or dt.date.today()
    # '12월 21일~22일' → '12월 21일 ~ 12월 22일'
    s = re.sub(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일\s*[~∼〜-]\s*(\d{1,2})\s*일",
               lambda m: f"{m.group(1)}월 {m.group(2)}일 ~ {m.group(1)}월 {m.group(3)}일", s)
    # 시각: '14시 30분' → '14:30', '14시' → '14:00'
    s = re.sub(r"(\d{1,2})\s*시\s*(\d{1,2})\s*분", lambda m: f"{int(m.group(1)):02d}:{int(m.group(2)):02d}", s)
    s = re.sub(r"(\d{1,2})\s*시(?![간작])", lambda m: f"{int(m.group(1)):02d}:00", s)
    found = list(_DATE_RE.finditer(s))
    if not found:
        return s
    out, last, prev = [], 0, None
    for i, mt in enumerate(found):
        y = int(mt.group("y")) if mt.group("y") else None
        mo, dd = int(mt.group("m")), int(mt.group("d"))
        try:
            day = dt.date(y, mo, dd) if y is not None else convert.guess_year(mo, dd, today)
        except ValueError:
            continue
        if day is None:
            continue
        if prev and y is None and day < prev:        # '12월 30일~1월 2일' 처럼 해를 넘기는 기간
            day = day.replace(year=prev.year + 1)
        txt = convert.format_date(day)
        if prev and prev.year == day.year:            # 기간의 뒷날짜는 연도 생략
            txt = f"{day.month}. {day.day}.({convert.WEEKDAYS[day.weekday()]})"
        out.append(s[last:mt.start()])
        out.append(txt)
        last, prev = mt.end(), day
    out.append(s[last:])
    res = "".join(out)
    res = re.sub(r"\s*[~∼〜-]\s*", " ~ ", res) if " ~ " not in res and re.search(r"\)\s*[~∼〜-]", res) else res
    return re.sub(r"\s{2,}", " ", res).strip()
