"""한결 공문 - 장바구니 캡처로 에듀파인 품목내역 엑셀과 품의 제목·개요를 만들어 주는 프로그램."""
import os
import subprocess
import sys

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QPlainTextEdit, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QScrollArea, QTabWidget,
)

import ai_client
import core
import samtheme
import smooth
import theme
from ai_client import short_name
from ai_page import AIPage
from excel_out import load_excel, resource_path, save_excel
from gongmun_page import GongmunPage
from settings import Settings
from theme import MessageBox
from ui_common import qimage_to_jpeg, run_in_thread

APP_TITLE = "공문"
VERSION = "2.1.0"

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")
MAX_IMAGES = 10

COLS = ["내용", "규격", "수량", "단위", "예상단가", "예상금액"]
C_NAME, C_SPEC, C_QTY, C_UNIT, C_PRICE, C_AMT = range(6)


# ------------------------------------------------------------------
# 이미지 처리
# ------------------------------------------------------------------
def pdf_to_pngs(path):
    import pymupdf
    out = []
    with pymupdf.open(path) as doc:
        for page in list(doc)[:MAX_IMAGES]:
            pix = page.get_pixmap(dpi=150)
            out.append(pix.tobytes("png"))
    return out


# ------------------------------------------------------------------
# 사진 넣는 칸
# ------------------------------------------------------------------
class DropList(QListWidget):
    filesDropped = Signal(list)
    imageDropped = Signal(QImage)

    def __init__(self):
        super().__init__()
        self.setObjectName("drop")
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(96, 96))
        self.setGridSize(QSize(112, 124))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setMinimumHeight(170)
        self.setWordWrap(True)

    def _set_hover(self, on):
        self.setProperty("hover", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            self._set_hover(True)
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._set_hover(False)

    def dropEvent(self, e):
        self._set_hover(False)
        md = e.mimeData()
        if md.hasUrls():
            self.filesDropped.emit([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        elif md.hasImage():
            self.imageDropped.emit(QImage(md.imageData()))
        e.acceptProposedAction()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count() == 0:
            from PySide6.QtGui import QFont, QPainter
            p = QPainter(self.viewport())
            p.setPen(QColor(theme.SUB))
            p.setFont(smooth._smooth_font(QFont(theme.jua, 10)))
            p.drawText(self.viewport().rect(), Qt.AlignCenter,
                       "장바구니를 캡처한 뒤 Ctrl+V\n또는 사진·PDF 파일을 끌어다 놓기")


# ------------------------------------------------------------------
# 설정 창
# ------------------------------------------------------------------
class KeyRow(QWidget):
    """회사 하나의 API 키 칸 (키 · 연결 확인 · 모델)."""
    EXTRA_CHOICES = ["mistral", "openrouter", "anthropic", "openai"]

    def __init__(self, dialog, settings: Settings, slot):
        super().__init__()
        self.dlg, self.s, self.slot = dialog, settings, slot
        self._fallbacks = self._text = None
        self.setObjectName("keyrow")
        g = QGridLayout(self)
        g.setContentsMargins(0, 6, 0, 6)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        if slot == "extra":
            self.prov = QComboBox()
            self.prov.addItem("기타 회사 (선택 안 함)", "")
            for p in self.EXTRA_CHOICES:
                self.prov.addItem(ai_client.PROVIDER_NAMES[p], p)
            self.prov.setCurrentIndex(max(self.prov.findData(self.s["extra_provider"] or ""), 0))
            self.prov.currentIndexChanged.connect(self._load)
            g.addWidget(self.prov, 0, 0)
        else:
            self.prov = None
            title = {"gemini": "구글 Gemini  (정확함)", "groq": "Groq  (빠름)"}[slot]
            g.addWidget(QLabel(title, objectName="rowTitle"), 0, 0)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText({"gemini": "AQ.… 또는 AIza… 키 붙여넣기", "groq": "gsk_… 키 붙여넣기"}.get(
            slot, "키 붙여넣기"))
        self.key.textChanged.connect(self._changed)
        g.addWidget(self.key, 0, 1)
        show = QCheckBox("보기")
        show.toggled.connect(lambda on: self.key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        g.addWidget(show, 0, 2)
        self.test_btn = QPushButton("연결 확인")
        self.test_btn.setObjectName("small")
        self.test_btn.clicked.connect(self._test)
        g.addWidget(self.test_btn, 0, 3)
        self.status = QLabel("", objectName="status")
        g.addWidget(self.status, 1, 0)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setToolTip("[연결 확인]을 누르면 자동으로 골라집니다. 보통은 그대로 두면 됩니다.")
        g.addWidget(self.model, 1, 1, 1, 3)
        g.setColumnStretch(1, 1)
        g.setColumnMinimumWidth(0, 190)
        self._load()

    def provider(self):
        return self.prov.currentData() if self.prov else self.slot

    def _load(self):
        p = self.provider()
        self.key.blockSignals(True)
        self.key.setText(self.s.get_key(p) if p else "")
        self.key.blockSignals(False)
        self.key.setEnabled(bool(p))
        self.test_btn.setEnabled(bool(p))
        self.model.clear()
        m = self.s.get_model(p) if p else {}
        if m.get("model"):
            self.model.addItem(m["model"])
        self._fallbacks = self._text = None
        if p and self.key.text() and m.get("model"):
            self._set_status("✓ 연결됨", True)
        else:
            self._changed(self.key.text())

    def _set_status(self, text, ok=False):
        self.status.setText(text)
        self.status.setObjectName("statusOk" if ok else "status")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _changed(self, text):
        p = self.provider()
        if not p:
            self._set_status("사용 안 함")
        elif not text.strip():
            self._set_status("한결의 키 사용 중" if p in self.s.shared_providers() else "키 없음")
        else:
            d = ai_client.detect_provider(text)
            if d and d != p:
                self._set_status(f"⚠ {ai_client.PROVIDER_NAMES[d].split(' (')[0]} 키 같아요")
            else:
                self._set_status("→ [연결 확인]을 눌러 주세요")

    def _test(self):
        key = self.key.text().strip()
        if not key:
            return
        self.test_btn.setEnabled(False)
        self._set_status("확인하는 중…")
        run_in_thread(self, ai_client.test_connection, (key, self.provider()), self._ok, self._fail)

    def _ok(self, res):
        _, picked = res
        chosen = picked["model"]
        self._fallbacks, self._text = picked["fallbacks"], picked["text"]
        self.test_btn.setEnabled(True)
        self.model.clear()
        self.model.addItems(picked["shown"] or [chosen])
        self.model.setCurrentText(chosen)
        self._set_status("✓ 연결됨", True)

    def _fail(self, msg):
        self.test_btn.setEnabled(True)
        self._set_status("✗ 연결 실패")
        MessageBox.warning(self.dlg, "연결 확인", msg)

    def save(self):
        p = self.provider()
        if self.slot == "extra":
            old = self.s["extra_provider"]
            if old and old != p:
                self.s.set_key(old, "")
            self.s["extra_provider"] = p or ""
        if not p:
            return
        self.s.set_key(p, self.key.text())
        model = self.model.currentText().strip()
        fb = [m for m in self._fallbacks if m != model] if self._fallbacks is not None else None
        if model or fb is not None:
            self.s.set_model(p, model, fb)
        if self._text:
            self.s.set_text_model(p, self._text)      # 공문 쓰기용 모델


class SettingsDialog(QDialog):
    def __init__(self, parent, settings: Settings):
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("설정")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # --- 탭 1: AI 연결 ---
        box = QWidget(objectName="panel")
        bl = QVBoxLayout(box)
        bl.setSpacing(8)
        prow = QHBoxLayout()
        prow.addWidget(QLabel("먼저 쓸 AI", objectName="rowTitle"))
        self.priority = QComboBox()
        self.priority.addItem("Groq 먼저 (빠름) — Gemini가 뒤에서 다시 확인", "groq")
        self.priority.addItem("Gemini 먼저 (정확) — 20초 넘으면 Groq 결과 사용", "gemini")
        self.priority.setCurrentIndex(max(self.priority.findData(self.s["priority"]), 0))
        prow.addWidget(self.priority, 1)
        bl.addLayout(prow)
        bl.addWidget(QLabel("키를 넣은 AI 모두에게 동시에 보내고, 늦게 온 답으로 합계를 한 번 더 확인합니다.\n"
                            "키는 하나만 넣어도 됩니다. 키를 넣은 뒤 [연결 확인] → 아래 [저장]을 눌러 주세요.\n"
                            "여기에 키가 하나도 없으면 한결의 [설정]에 저장한 키를 씁니다.",
                            objectName="hint"))
        self.rows_ai = [KeyRow(self, self.s, "gemini"), KeyRow(self, self.s, "groq"),
                        KeyRow(self, self.s, "extra")]
        for r in self.rows_ai:
            bl.addWidget(r)
        help_btn = QPushButton("무료 API 키 받는 방법")
        help_btn.setObjectName("small")
        help_btn.clicked.connect(lambda: show_key_help(self))
        bl.addWidget(help_btn, 0, Qt.AlignLeft)
        bl.addStretch(1)
        tabs.addTab(self._scroll(box), "AI 연결")

        # --- 탭 2: 엑셀 ---
        box2 = QWidget(objectName="panel")
        form = QFormLayout(box2)
        form.setLabelAlignment(Qt.AlignRight)
        form.setVerticalSpacing(10)
        self.ship = QComboBox()
        self.ship.addItem("해당 업체 품목 바로 다음 줄에 넣기", "after")
        self.ship.addItem("맨 아래 한 줄로 합쳐 넣기", "bottom")
        self.ship.addItem("배송비 빼기", "exclude")
        self.ship.setCurrentIndex(max(self.ship.findData(self.s["shipping_mode"]), 0))
        form.addRow("배송비", self.ship)
        self.ship_unit = QLineEdit(self.s["shipping_unit"])
        form.addRow("배송비 단위", self.ship_unit)
        self.name_mode = QComboBox()
        self.name_mode.addItem("짧게 정리 (예: 무소음 벽시계)", "short")
        self.name_mode.addItem("쇼핑몰 상품명 그대로", "original")
        self.name_mode.setCurrentIndex(max(self.name_mode.findData(self.s["name_mode"]), 0))
        form.addRow("상품명", self.name_mode)
        self.count_word = QComboBox()
        self.count_word.addItem("○○ 외 2종", "종")
        self.count_word.addItem("○○ 외 2건", "건")
        self.count_word.setCurrentIndex(max(self.count_word.findData(self.s["count_word"]), 0))
        form.addRow("개요의 품목 수 표기", self.count_word)
        drow = QHBoxLayout()
        self.save_dir = QLineEdit(self.s["save_dir"])
        self.save_dir.setPlaceholderText("비우면 바탕화면")
        pick = QPushButton("찾기")
        pick.setObjectName("small")
        pick.clicked.connect(self._pick_dir)
        drow.addWidget(self.save_dir, 1)
        drow.addWidget(pick)
        form.addRow("엑셀 저장 폴더", drow)
        self.open_after = QCheckBox("저장 후 폴더 열기")
        self.open_after.setChecked(bool(self.s["open_folder_after_save"]))
        form.addRow("", self.open_after)
        tabs.addTab(self._scroll(box2), "작성 방식")

        # --- 저장 버튼 (항상 보이게 아래에 고정) ---
        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Save).setText("저장")
        btns.button(QDialogButtonBox.Save).setObjectName("primary")
        btns.button(QDialogButtonBox.Cancel).setText("취소")
        btns.accepted.connect(self._save)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        # 화면 크기에 맞추기 (작은 노트북 화면에서도 저장 버튼이 보이게)
        scr = QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else None
        h = min(640, avail.height() - 80) if avail else 640
        self.resize(720, max(h, 420))
        self._saved = False

    @staticmethod
    def _scroll(w):
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(w)
        return sa

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "엑셀 저장 폴더", self.save_dir.text() or self.s.save_dir())
        if d:
            self.save_dir.setText(d)

    def _changed_keys(self):
        return any((r.provider() and r.key.text().strip() != self.s.get_key(r.provider())) for r in self.rows_ai)

    def reject(self):
        if not self._saved and self._changed_keys():
            ans = MessageBox.question(self, "설정", "바꾼 API 키를 저장할까요?",
                                       MessageBox.Save | MessageBox.Discard | MessageBox.Cancel)
            if ans == MessageBox.Save:
                self._save()
                return
            if ans == MessageBox.Cancel:
                return
        super().reject()

    def _save(self):
        for r in self.rows_ai:
            r.save()
        self.s["priority"] = self.priority.currentData()
        self.s["shipping_mode"] = self.ship.currentData()
        self.s["shipping_unit"] = self.ship_unit.text().strip() or "식"
        self.s["name_mode"] = self.name_mode.currentData()
        self.s["count_word"] = self.count_word.currentData()
        self.s["save_dir"] = self.save_dir.text().strip()
        self.s["open_folder_after_save"] = self.open_after.isChecked()
        self.s.save()
        self._saved = True
        self.accept()


def show_key_help(parent):
    MessageBox.information(parent, "무료 API 키 받는 방법", (
        "[구글 Gemini] 글자 읽기가 가장 정확합니다. 사람이 몰리면 느릴 수 있어요.\n"
        "  aistudio.google.com → 구글 로그인 → Get API key → Create API key\n"
        "  → 'AQ.…'(예전에는 'AIza…')로 시작하는 키 복사\n\n"
        "[Groq] 아주 빠릅니다. 구글이 바쁠 때 쓰기 좋아요.\n"
        "  console.groq.com → 구글 계정으로 가입 → 왼쪽 'API Keys' → Create API Key\n"
        "  → 'gsk_…'로 시작하는 키 복사 (만든 직후에만 보이니 바로 복사)\n\n"
        "[기타 회사] Mistral·OpenRouter·Claude·ChatGPT 키도 '기타 회사'에서 골라 넣을 수 있어요.\n\n"
        "키를 붙여넣고 [연결 확인] → [저장]을 누르면 됩니다.\n"
        "※ 무료 키는 1분·하루 사용량 제한이 있지만 품의 작성에는 보통 충분합니다.\n"
        "※ API 키는 비밀번호처럼 다른 사람에게 알려 주지 마세요."))


PRIVACY_TEXT = (
    "이 프로그램은 넣은 사진과 [공문(AI)]에 쓴 메모를 설정한 AI 회사(구글·Groq 등)로 보냅니다.\n\n"
    "• 사진이나 메모에 이름·주소·전화번호 같은 개인정보가 있으면 그 부분은 빼고 넣어 주세요.\n"
    "• API 키는 이 컴퓨터에만 암호화해서 저장되고, 다른 곳으로 보내지 않습니다.\n"
    "• AI가 숫자를 잘못 읽을 수 있으니, 저장하거나 복사하기 전에 내용을 꼭 확인해 주세요."
)

PREFER_SECONDS = 20

# 탭: (설정에 저장하는 이름, 탭 글자, 제목 아래 설명)
TABS = (
    ("ai", "공문(AI)", "메모와 사진 → AI가 쓴 공문 본문"),
    ("pumui", "품의(AI)", "장바구니 캡처 → 에듀파인 품목내역 엑셀 + 품의 제목·개요"),
    ("gongmun", "공문 틀", "틀을 누르면 공문 본문 복사 → 기안기에 Ctrl+V"),
)


def read_job(cfg, images, run_id):
    """회사 하나로 읽기. 실패해도 예외 대신 결과로 돌려준다 (어느 회사인지 알기 위해)."""
    try:
        return run_id, cfg["provider"], True, ai_client.analyze_provider(cfg, images)
    except ai_client.AIError as e:
        return run_id, cfg["provider"], False, str(e)
    except Exception as e:
        return run_id, cfg["provider"], False, f"예상하지 못한 오류: {type(e).__name__}: {e}"


# ------------------------------------------------------------------
# 메인 창
# ------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.s = Settings()
        self.s.import_from_hangul()
        self.images = []          # [(mime, bytes)]
        self.auto_store = ""
        self.body_manual = False
        self._filling = False
        self.run_id = 0
        self.setWindowTitle(f"{APP_TITLE} · 품의 {VERSION}")
        self.resize(1320, 880)
        icon_path = samtheme.icon_path("pumui", resource_path("icon.ico"))
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.wait_timer = QTimer(self)
        self.wait_timer.setSingleShot(True)
        self.wait_timer.timeout.connect(self._wait_over)
        self._build()
        QShortcut(QKeySequence.Paste, self, activated=self.paste_clipboard)
        self.refresh_status()

    # ---------------- 화면 구성 ----------------
    def _build(self):
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 14, 18, 12)
        outer.setSpacing(12)

        top = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(0)
        tl.addWidget(QLabel(APP_TITLE, objectName="appTitle"))
        self.sub = QLabel("", objectName="appSub")
        tl.addWidget(self.sub)
        top.addLayout(tl)
        top.addStretch(1)
        self.status = QLabel("", objectName="status")
        top.addWidget(self.status)
        sbtn = QPushButton("⚙ 설정")
        sbtn.clicked.connect(self.open_settings)
        top.addWidget(sbtn)
        outer.addLayout(top)

        self.tabs = QTabWidget()
        pages = {"pumui": self._pumui_page, "gongmun": self._gongmun_page, "ai": self._ai_page}
        for key, label, _ in TABS:
            self.tabs.addTab(pages[key](), label)
        keys = [t[0] for t in TABS]
        last = self.s["last_tab"]
        self.tabs.setCurrentIndex(keys.index(last) if last in keys else 0)
        heights = []   # 탭마다 설명 줄 높이가 달라 탭 줄이 움직이지 않게 가장 높은 값으로 고정
        self.sub.ensurePolished()
        for _, _, text in TABS:
            self.sub.setText(text)
            heights.append(self.sub.sizeHint().height())
        self.sub.setFixedHeight(max(heights))
        self.sub.setText(TABS[self.tabs.currentIndex()][2])
        self.tabs.currentChanged.connect(self._tab_changed)
        outer.addWidget(self.tabs, 1)
        self.setCentralWidget(root)

    def current_tab(self):
        return TABS[self.tabs.currentIndex()][0]

    def _tab_changed(self, i):
        """제목 아래 설명을 바꾸고, 다음에 켤 때 보여 줄 탭을 기억한다."""
        self.sub.setText(TABS[i][2])
        self.s["last_tab"] = TABS[i][0]
        try:
            self.s.save()
        except OSError:
            pass   # 탭을 기억하지 못해도 쓰는 데는 문제없다

    def _pumui_page(self):
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(12)
        split.addWidget(self._left_panel())
        split.addWidget(self._right_panel())
        split.setSizes([360, 960])
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.addWidget(split)
        return page

    def _gongmun_page(self):
        page = GongmunPage()
        page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        return page

    def _ai_page(self):
        self.ai_page = AIPage(self.s)
        self.ai_page.needSettings.connect(self.open_settings)
        return self.ai_page

    def _left_panel(self):
        w = QWidget(objectName="panel")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 14, 16, 16)
        lay.setSpacing(10)
        lay.addWidget(QLabel("① 장바구니 사진", objectName="step"))
        lay.addWidget(QLabel("어느 쇼핑몰이든 장바구니(또는 견적서 PDF)를\n캡처해서 Ctrl+V로 넣으세요. 여러 장 가능.",
                             objectName="hint"))
        self.drop = DropList()
        self.drop.filesDropped.connect(self.add_files)
        self.drop.imageDropped.connect(self.add_qimage)
        lay.addWidget(self.drop, 1)
        r = QGridLayout()
        for i, (text, fn) in enumerate((("파일 선택", self.pick_files), ("붙여넣기", self.paste_clipboard),
                                         ("선택 삭제", self.remove_selected), ("모두 지우기", self.clear_images))):
            b = QPushButton(text)
            b.setObjectName("small")
            b.clicked.connect(fn)
            r.addWidget(b, i // 2, i % 2)
        lay.addLayout(r)
        self.run_btn = QPushButton("AI로 장바구니 읽기")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run_ai)
        lay.addWidget(self.run_btn)

        line = QFrame(objectName="line")
        line.setFixedHeight(1)
        lay.addWidget(line)
        lay.addWidget(QLabel("또는 직접 쓴 품목내역 엑셀", objectName="rowTitle"))
        lay.addWidget(QLabel("에듀파인에 올릴 엑셀을 불러오면 금액을 검토하고\n본문만 써 줍니다. (AI 읽기 없이 바로)",
                             objectName="hint"))
        xb = QPushButton("📂 엑셀 불러오기")
        xb.clicked.connect(self.pick_excel)
        lay.addWidget(xb)
        return w

    def _right_panel(self):
        w = QWidget(objectName="panel")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 14, 16, 16)
        lay.setSpacing(10)

        h = QHBoxLayout()
        h.addWidget(QLabel("② 품목내역 (직접 고칠 수 있어요)", objectName="step"))
        h.addStretch(1)
        for text, fn in (("+ 줄 추가", self.add_row), ("- 줄 삭제", self.del_row),
                         ("▲", lambda: self.move_row(-1)), ("▼", lambda: self.move_row(1))):
            b = QPushButton(text)
            b.setObjectName("small")
            b.clicked.connect(fn)
            h.addWidget(b)
        lay.addLayout(h)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(C_NAME, QHeaderView.Stretch)
        for c, wdt in ((C_SPEC, 150), (C_QTY, 56), (C_UNIT, 56), (C_PRICE, 100), (C_AMT, 110)):
            hh.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, wdt)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self.on_item_changed)
        lay.addWidget(self.table, 3)

        self.warn = QLabel("", objectName="warn")
        self.warn.setWordWrap(True)
        self.warn.hide()
        lay.addWidget(self.warn)
        br = QHBoxLayout()
        tv = QVBoxLayout()
        tv.setSpacing(0)
        self.total = QLabel("합계 0원", objectName="total")
        self.verify = QLabel("", objectName="verifyWait")
        tv.addWidget(self.total)
        vrow = QHBoxLayout()
        vrow.setSpacing(6)
        vrow.addWidget(self.verify)
        self.switch_btn = QPushButton("")
        self.switch_btn.setObjectName("small")
        self.switch_btn.hide()
        self.switch_btn.clicked.connect(self._switch_clicked)
        vrow.addWidget(self.switch_btn)
        vrow.addStretch(1)
        tv.addLayout(vrow)
        br.addLayout(tv)
        br.addStretch(1)
        self.save_btn = QPushButton("엑셀로 저장 (에듀파인 '품목내역(통합)' 양식)")
        self.save_btn.clicked.connect(self.save_xlsx)
        br.addWidget(self.save_btn)
        lay.addLayout(br)

        line = QFrame(objectName="line")
        line.setFixedHeight(1)
        lay.addWidget(line)

        lay.addWidget(QLabel("③ 품의 제목·개요 (복사해서 에듀파인에 붙여넣기)", objectName="step"))
        body_row = QHBoxLayout()
        body_row.setSpacing(12)

        # 왼쪽: 제목·개요
        left = QGridLayout()
        left.setHorizontalSpacing(8)
        left.addWidget(QLabel("제목"), 0, 0)
        self.title_edit = QLineEdit()
        self.title_edit.textChanged.connect(self.update_bytes)
        left.addWidget(self.title_edit, 0, 1)
        self.title_bytes = QLabel("", objectName="bytes")
        left.addWidget(self.title_bytes, 0, 2)
        cb1 = QPushButton("제목 복사")
        cb1.setObjectName("small")
        cb1.clicked.connect(lambda: self.copy_text(self.title_edit.text(), "제목"))
        left.addWidget(cb1, 0, 3)
        left.addWidget(QLabel("개요"), 1, 0, Qt.AlignTop)
        self.body_edit = QPlainTextEdit()
        self.body_edit.textChanged.connect(self.on_body_typed)
        left.addWidget(self.body_edit, 1, 1, 1, 3)
        foot = QHBoxLayout()
        self.body_bytes = QLabel("", objectName="bytes")
        foot.addWidget(self.body_bytes)
        foot.addStretch(1)
        cb2 = QPushButton("개요 복사")
        cb2.clicked.connect(lambda: self.copy_text(self.body_edit.toPlainText(), "개요"))
        foot.addWidget(cb2)
        left.addLayout(foot, 2, 1, 1, 3)
        left.setColumnStretch(1, 1)
        body_row.addLayout(left, 1)

        # 오른쪽: 간단 질문 + AI로 쓰기
        q = QWidget(objectName="subpanel")
        q.setFixedWidth(270)
        ql = QVBoxLayout(q)
        ql.setContentsMargins(12, 10, 12, 12)
        ql.setSpacing(6)
        ql.addWidget(QLabel("간단히 적으면 AI가 써 줘요", objectName="rowTitle"))
        self.purpose = QLineEdit()
        self.purpose.setPlaceholderText("예: 과학탐구반 실험 활동")
        self.use_date = QLineEdit()
        self.use_date.setPlaceholderText("예: 12월 21일 → 2026. 12. 21.(월)")
        self.store = QLineEdit()
        self.store.setPlaceholderText("예: G마켓 (사진에서 자동)")
        self.date_hint = QLabel("", objectName="hint")
        for label, e in (("품의 목적", self.purpose), ("사용 날짜", self.use_date), ("구매처", self.store)):
            ql.addWidget(QLabel(label, objectName="hint"))
            ql.addWidget(e)
            e.textChanged.connect(self.regenerate_text)
            if e is self.use_date:
                ql.addWidget(self.date_hint)
        self.use_date.textChanged.connect(self.update_date_hint)
        ql.addSpacing(4)
        self.write_btn = QPushButton("✨ AI로 제목·개요 쓰기")
        self.write_btn.clicked.connect(self.write_with_ai)
        ql.addWidget(self.write_btn)
        self.reset_body_btn = QPushButton("기본 틀로 되돌리기")
        self.reset_body_btn.setObjectName("small")
        self.reset_body_btn.clicked.connect(self.reset_body)
        ql.addWidget(self.reset_body_btn)
        ql.addStretch(1)
        body_row.addWidget(q)
        lay.addLayout(body_row, 2)
        self.regenerate_text()
        return w

    # ---------------- 상태 ----------------
    def refresh_status(self):
        cfgs = self.s.active_configs()
        if cfgs:
            self.status.setObjectName("statusOk")
            self.status.setText("● " + " → ".join(short_name(c["provider"]) for c in cfgs))
        else:
            self.status.setObjectName("status")
            self.status.setText("● API 키 없음 — 설정에서 넣어 주세요")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def open_settings(self):
        dlg = SettingsDialog(self, self.s)
        if dlg.exec():
            self.refresh_status()
            self.regenerate_text()

    # ---------------- 사진 ----------------
    def _add_png(self, png: bytes, label: str):
        if len(self.images) >= MAX_IMAGES:
            MessageBox.information(self, APP_TITLE, f"사진은 한 번에 {MAX_IMAGES}장까지 넣을 수 있습니다.")
            return False
        self.images.append(("image/jpeg", png))
        pm = QPixmap()
        pm.loadFromData(png)
        item = QListWidgetItem(QIcon(pm.scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation)), label)
        self.drop.addItem(item)
        return True

    def add_qimage(self, img: QImage, label=None):
        if img.isNull():
            return
        self._add_png(qimage_to_jpeg(img), label or f"캡처 {len(self.images) + 1}")

    def add_files(self, paths):
        for p in paths:
            low = p.lower()
            name = os.path.basename(p)
            try:
                if low.endswith((".xlsx", ".xlsm", ".xls")):
                    self.import_excel(p)
                    continue
                if low.endswith(".pdf"):
                    for i, png in enumerate(pdf_to_pngs(p), 1):
                        img = QImage.fromData(png)
                        if not self._add_png(qimage_to_jpeg(img), f"{name[:14]} p{i}"):
                            return
                elif low.endswith(IMAGE_EXT):
                    img = QImage(p)
                    if img.isNull():
                        raise ValueError("그림을 열 수 없음")
                    if not self._add_png(qimage_to_jpeg(img), name[:18]):
                        return
            except Exception as e:
                MessageBox.warning(self, APP_TITLE, f"'{name}' 파일을 열지 못했습니다.\n{e}")

    def pick_excel(self):
        f, _ = QFileDialog.getOpenFileName(self, "품목내역 엑셀 불러오기", self.s.save_dir(), "엑셀 (*.xls *.xlsx *.xlsm)")
        if f:
            self.import_excel(f)

    def import_excel(self, path):
        if self.table.rowCount() and MessageBox.question(
                self, APP_TITLE, "지금 표의 내용을 엑셀 내용으로 바꿀까요?") != MessageBox.Yes:
            return
        try:
            rows, issues = load_excel(path)
        except Exception as e:
            MessageBox.warning(self, APP_TITLE, f"엑셀을 읽지 못했습니다.\n{e}")
            return
        self.run_id += 1          # 진행 중인 AI 읽기 결과는 무시
        self._reset_run_btn()
        self.fill_table(rows)
        self.base_warnings = issues
        self.show_warnings(issues)
        total = core.total_of(rows)
        self.verify.setObjectName("verifyOk" if not issues else "verifyWait")
        self.verify.setText(f"✓ 엑셀 검토 완료: 문제 없음 (합계 {total:,}원)" if not issues
                            else f"⚠ 엑셀 검토: 확인할 곳 {len(issues)}개")
        self.verify.style().unpolish(self.verify)
        self.verify.style().polish(self.verify)
        self.body_manual = False
        self.regenerate_text()
        self.statusBar().showMessage(f"엑셀을 불러왔습니다: {os.path.basename(path)}", 8000)

    def pick_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "장바구니 사진 또는 견적서 PDF", "",
            "사진·PDF·엑셀 (*.png *.jpg *.jpeg *.bmp *.webp *.gif *.pdf *.xls *.xlsx *.xlsm)")
        if files:
            self.add_files(files)

    def paste_clipboard(self):
        focus = QApplication.focusWidget()
        if self.current_tab() != "pumui":   # 다른 탭에서 누른 Ctrl+V가 장바구니 사진으로 들어가지 않게
            if isinstance(focus, (QLineEdit, QPlainTextEdit)):
                focus.paste()
            elif self.current_tab() == "ai":
                self.ai_page.paste_image()
            return
        md = QApplication.clipboard().mimeData()
        if md.hasImage():
            self.add_qimage(QImage(md.imageData()))
        elif md.hasUrls() and any(u.isLocalFile() for u in md.urls()):
            self.add_files([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        elif isinstance(focus, (QLineEdit, QPlainTextEdit)):
            focus.paste()
        elif self.table.hasFocus():
            pass
        else:
            MessageBox.information(self, APP_TITLE, "클립보드에 사진이 없습니다.\n"
                                    "윈도우 캡처(Win+Shift+S)로 장바구니를 찍은 뒤 다시 눌러 주세요.")

    def remove_selected(self):
        rows = sorted((self.drop.row(i) for i in self.drop.selectedItems()), reverse=True)
        for r in rows:
            self.drop.takeItem(r)
            del self.images[r]

    def clear_images(self):
        self.drop.clear()
        self.images.clear()

    # ---------------- AI로 읽기 (여러 회사 동시) ----------------
    def run_ai(self):
        if not self.images:
            MessageBox.information(self, APP_TITLE, "먼저 장바구니 사진을 넣어 주세요.")
            return
        configs = self.s.active_configs()
        if not configs:
            MessageBox.information(self, APP_TITLE, "설정에서 API 키를 먼저 넣어 주세요.")
            self.open_settings()
            return
        if self.table.rowCount() and MessageBox.question(
                self, APP_TITLE, "지금 표의 내용을 새로 읽은 내용으로 바꿀까요?") != MessageBox.Yes:
            return
        self.run_id += 1
        self.cfg_order = [c["provider"] for c in configs]
        self.pending = set(self.cfg_order)
        self.results, self.errors, self.verified = {}, {}, set()
        self.filled_by = None
        self.waited = len(configs) == 1
        self.run_btn.setEnabled(False)
        self.run_btn.setText(f"AI가 읽는 중… ({' · '.join(short_name(p) for p in self.cfg_order)})")
        self.verify.setText("")
        for cfg in configs:
            run_in_thread(self, read_job, (cfg, list(self.images), self.run_id), self._read_result, self._read_crash)
        self.wait_timer.start(PREFER_SECONDS * 1000)

    def _read_crash(self, msg):
        MessageBox.warning(self, "AI 읽기 실패", msg)

    def _wait_over(self):
        self.waited = True
        if self.filled_by is None and self.pending:
            self.run_btn.setText("먼저 끝나는 AI 결과를 기다리는 중…")
        self._decide()

    def _read_result(self, payload):
        rid, p, ok, data = payload
        if rid != self.run_id:
            return
        self.pending.discard(p)
        if ok:
            nm = data.get("_new_model")
            if nm:   # 회사가 모델 이름을 바꿔서 새 모델로 읽은 경우 → 다음부터 그 모델 사용
                self.s.set_model(nm["provider"], nm["model"], nm["fallbacks"])
                self.s.save()
            self.results[p] = data
        else:
            self.errors[p] = data
        self._decide()

    def _decide(self):
        first = self.cfg_order[0]
        if self.filled_by is None:
            pick = None
            if first in self.results:
                pick = first
            elif (self.waited or first in self.errors) and self.results:
                pick = next(p for p in self.cfg_order if p in self.results)
            if pick:
                self._fill_from(pick)
            elif not self.pending:
                self._reset_run_btn()
                self.wait_timer.stop()
                msg = "\n\n".join(f"[{short_name(p)}] {e}" for p, e in self.errors.items())
                MessageBox.warning(self, "AI 읽기 실패", "연결한 AI가 모두 실패했습니다.\n\n" + msg)
                return
        if self.filled_by:
            self._verify_others()

    def _fill_from(self, p):
        self.filled_by = p
        self.switch_btn.hide()
        self.wait_timer.stop()
        self._reset_run_btn()
        data = self.results[p]
        res = core.build_rows(data, self.s["shipping_mode"], self.s["name_mode"], self.s["shipping_unit"])
        self.fill_table(res.rows)
        self.base_warnings = res.warnings
        self.show_warnings(res.warnings)
        mall = (data.get("mall") or "").strip()
        if mall and (not self.store.text().strip() or self.store.text().strip() == self.auto_store):
            self.store.setText(mall)
            self.auto_store = mall
        self.body_manual = False
        self.regenerate_text()
        self.statusBar().showMessage(f"{short_name(p)}가 읽었습니다. (모델: {data.get('_model_used', '')})", 15000)
        self.table_edited = False

    def _verify_others(self):
        base = self.results[self.filled_by]
        a = ai_client._sum_total(base)
        for p, r in self.results.items():
            if p == self.filled_by or p in self.verified:
                continue
            self.verified.add(p)
            b = ai_client._sum_total(r)
            if a and b and a == b:
                self.verify.setObjectName("verifyOk")
                self.verify.setText(f"✓ {short_name(p)}로 다시 확인: 합계가 같습니다")
            elif a and b:
                ea, eb = core.mismatch_count(base), core.mismatch_count(r)
                if eb < ea:
                    # 나중에 온 답이 화면의 합계와 더 잘 맞음 → 그쪽이 더 정확
                    old = self.filled_by
                    if not getattr(self, "table_edited", False):
                        self.verified.add(old)
                        self._fill_from(p)
                        self.verify.setObjectName("verifyOk")
                        self.verify.setText(f"✓ {short_name(p)} 결과가 화면 금액과 더 잘 맞아 바꿨습니다 "
                                            f"({short_name(old)} {a:,}원 → {b:,}원)")
                        self.verify.style().unpolish(self.verify)
                        self.verify.style().polish(self.verify)
                        return
                    self.switch_target = p
                    self.switch_btn.setText(f"{short_name(p)} 결과로 바꾸기")
                    self.switch_btn.show()
                self.verify.setObjectName("verifyWait")
                self.verify.setText(f"⚠ {short_name(p)}는 {b:,}원으로 읽었습니다")
                self.show_warnings(self.base_warnings + [
                    f"AI마다 읽은 합계가 다릅니다: {short_name(self.filled_by)} {a:,}원 / {short_name(p)} {b:,}원. "
                    f"표의 금액을 장바구니와 꼭 비교해 주세요."])
            self.verify.style().unpolish(self.verify)
            self.verify.style().polish(self.verify)
        if self.pending and not self.verified:
            self.verify.setObjectName("verifyWait")
            self.verify.setText(f"… {', '.join(short_name(p) for p in self.pending)}로 다시 확인하는 중")
            self.verify.style().unpolish(self.verify)
            self.verify.style().polish(self.verify)

    def _switch_clicked(self):
        p = getattr(self, "switch_target", None)
        if p and p in self.results:
            if MessageBox.question(self, APP_TITLE, f"직접 고친 내용이 사라집니다. {short_name(p)} 결과로 바꿀까요?") \
                    != MessageBox.Yes:
                return
            self.verified.add(self.filled_by)
            self._fill_from(p)
            self.verify.setText(f"✓ {short_name(p)} 결과로 바꿨습니다")

    def _reset_run_btn(self):
        self.run_btn.setEnabled(True)
        self.run_btn.setText("AI로 장바구니 읽기")

    # ---------------- 표 ----------------
    def _cell(self, text, editable=True, right=False, data=None):
        it = QTableWidgetItem(str(text))
        if not editable:
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            it.setForeground(QColor(theme.SUB))
        if right:
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if data is not None:
            it.setData(Qt.UserRole, data)
        return it

    def _set_row(self, r, row: core.Row):
        self.table.setItem(r, C_NAME, self._cell(row.name, data={"kind": row.kind, "short": row.short}))
        self.table.setItem(r, C_SPEC, self._cell(row.spec))
        self.table.setItem(r, C_QTY, self._cell(row.qty, right=True))
        self.table.setItem(r, C_UNIT, self._cell(row.unit))
        self.table.setItem(r, C_PRICE, self._cell(f"{row.price:,}", right=True))
        self.table.setItem(r, C_AMT, self._cell(f"{row.amount:,}", editable=False, right=True))

    def fill_table(self, rows):
        self._filling = True
        self.table.setRowCount(0)
        for r, row in enumerate(rows):
            self.table.insertRow(r)
            self._set_row(r, row)
        self._filling = False
        self.update_total()

    def _rows_all(self, skip_empty=False):
        out = []
        for r in range(self.table.rowCount()):
            def t(c):
                it = self.table.item(r, c)
                return it.text().strip() if it else ""
            meta = (self.table.item(r, C_NAME).data(Qt.UserRole) if self.table.item(r, C_NAME) else None) or {}
            name = t(C_NAME)
            if skip_empty and not name:
                continue
            out.append(core.Row(kind=meta.get("kind", "item"), name=name, short=meta.get("short") or name,
                                spec=t(C_SPEC), qty=core._int(t(C_QTY), 1),
                                unit=t(C_UNIT) or "개", price=core._int(t(C_PRICE), 0)))
        return out

    def rows(self):
        return self._rows_all(skip_empty=True)

    def on_item_changed(self, item):
        if self._filling:
            return
        self.table_edited = True
        r, c = item.row(), item.column()
        self._filling = True
        if c == C_NAME:
            meta = item.data(Qt.UserRole) or {}
            item.setData(Qt.UserRole, dict(meta, short=item.text().strip()))
        if c in (C_QTY, C_PRICE):
            v = core._int(item.text(), 1 if c == C_QTY else 0)
            item.setText(f"{v:,}" if c == C_PRICE else str(v))
        qty = core._int(self.table.item(r, C_QTY).text() if self.table.item(r, C_QTY) else "1", 1)
        price = core._int(self.table.item(r, C_PRICE).text() if self.table.item(r, C_PRICE) else "0", 0)
        amt = self.table.item(r, C_AMT)
        if amt is None:
            self.table.setItem(r, C_AMT, self._cell("0", editable=False, right=True))
            amt = self.table.item(r, C_AMT)
        amt.setText(f"{qty * price:,}")
        self._filling = False
        self.update_total()

    def update_total(self):
        rows = self.rows()
        total = core.total_of(rows)
        n = len([r for r in rows if r.kind == "item"])
        self.total.setText(f"합계 {total:,}원  ·  품목 {n}개")
        if self.body_manual and hasattr(self, "body_edit"):
            self.statusBar().showMessage("표가 바뀌었습니다. 개요의 금액이 맞는지 확인하거나 [AI로 제목·개요 쓰기]를 다시 눌러 주세요.", 8000)
        self.regenerate_text()

    def add_row(self):
        r = self.table.currentRow() + 1 if self.table.currentRow() >= 0 else self.table.rowCount()
        self._filling = True
        self.table.insertRow(r)
        self._set_row(r, core.Row(name="", qty=1, unit="개", price=0))
        self._filling = False
        self.table.setCurrentCell(r, C_NAME)
        self.table.editItem(self.table.item(r, C_NAME))

    def del_row(self):
        self.table_edited = True
        for r in sorted({i.row() for i in self.table.selectedItems()}, reverse=True):
            self.table.removeRow(r)
        self.update_total()

    def move_row(self, d):
        r = self.table.currentRow()
        if r < 0 or not (0 <= r + d < self.table.rowCount()):
            return
        rows = self._rows_all()
        rows[r], rows[r + d] = rows[r + d], rows[r]
        self.fill_table(rows)
        self.table.selectRow(r + d)

    def show_warnings(self, warns):
        if warns:
            self.warn.setText("⚠ 확인해 주세요\n" + "\n".join("• " + w for w in warns))
            self.warn.show()
        else:
            self.warn.hide()

    # ---------------- 제목·개요 ----------------
    def regenerate_text(self):
        if not hasattr(self, "title_edit"):
            return
        if not self.body_manual:
            rows = self.rows()
            self.title_edit.blockSignals(True)
            self.title_edit.setText(core.make_title(self.purpose.text()))
            self.title_edit.blockSignals(False)
            body = core.make_body(rows, self.purpose.text(), self.use_date.text(), self.store.text(),
                                  self.s["default_related"] or "학교교육계획", self.s["count_word"],
                                  self.s["attach_text"])
            self.body_edit.blockSignals(True)
            self.body_edit.setPlainText(body)
            self.body_edit.blockSignals(False)
        self.update_bytes()

    def update_date_hint(self):
        import datetime as dt
        raw = self.use_date.text().strip()
        f = core.format_date(raw)
        if not raw or f == raw:
            self.date_hint.setText("")
            return
        msg = f"→ {f}"
        try:
            y, mo, d = [int(x) for x in f.split("(")[0].replace(" ", "").split(".")[:3]]
            if dt.date(y, mo, d) < dt.date.today():
                msg += "  ⚠ 지난 날짜예요"
        except Exception:
            pass
        self.date_hint.setText(msg)

    def on_body_typed(self):
        self.body_manual = True
        self.update_bytes()

    def reset_body(self):
        self.body_manual = False
        self.regenerate_text()

    def write_with_ai(self):
        rows = self.rows()
        if not rows:
            MessageBox.information(self, APP_TITLE, "먼저 장바구니를 읽어 품목내역을 채워 주세요.")
            return
        if not self.purpose.text().strip():
            MessageBox.information(self, APP_TITLE, "'품의 목적'을 한 줄 적어 주세요.\n예: 과학탐구반 실험 활동")
            self.purpose.setFocus()
            return
        configs = self.s.active_configs()
        if not configs:
            self.open_settings()
            return
        items = ", ".join(f"{r.short or r.name} {r.qty}{r.unit}" for r in rows if r.kind == "item")
        facts = {
            "purpose": self.purpose.text(), "use_date": core.format_date(self.use_date.text()), "store": self.store.text(),
            "items": items, "summary": core.item_summary(rows, self.s["count_word"]),
            "budget": core.budget_text(rows), "related": self.s["default_related"] or "학교교육계획",
            "attach": self.s["attach_text"] or "지출(지급)품의서 1부.",
        }
        self.write_btn.setEnabled(False)
        self.write_btn.setText("AI가 쓰는 중…")
        run_in_thread(self, ai_client.write_body, (configs, facts), self._write_ok, self._write_fail,
                      on_progress=self.write_btn.setText)

    def _write_ok(self, res):
        self.write_btn.setEnabled(True)
        self.write_btn.setText("✨ AI로 제목·개요 쓰기")
        self.body_manual = True
        if res.get("title"):
            self.title_edit.setText(res["title"])
        self.body_edit.blockSignals(True)
        self.body_edit.setPlainText(res["body"])
        self.body_edit.blockSignals(False)
        self.update_bytes()
        self.statusBar().showMessage(f"{short_name(res.get('_provider_used'))}가 제목·개요를 썼습니다. 내용을 확인해 주세요.", 10000)

    def _write_fail(self, msg):
        self.write_btn.setEnabled(True)
        self.write_btn.setText("✨ AI로 제목·개요 쓰기")
        MessageBox.warning(self, "AI 본문 쓰기", msg)

    def update_bytes(self):
        tb = core.edufine_bytes(self.title_edit.text())
        bb = core.edufine_bytes(self.body_edit.toPlainText())
        self.title_bytes.setText(f"{tb}/300Byte")
        self.title_bytes.setObjectName("bytesOver" if tb > 300 else "bytes")
        self.body_bytes.setText(f"{bb} / 2000Byte")
        self.body_bytes.setObjectName("bytesOver" if bb > 2000 else "bytes")
        for w in (self.title_bytes, self.body_bytes):
            w.style().unpolish(w)
            w.style().polish(w)

    def copy_text(self, text, what):
        QApplication.clipboard().setText(text)
        self.statusBar().showMessage(f"{what}을(를) 복사했습니다. 에듀파인에 Ctrl+V로 붙여넣으세요.", 4000)

    # ---------------- 저장 ----------------
    def save_xlsx(self):
        rows = self.rows()
        if not rows:
            MessageBox.information(self, APP_TITLE, "표에 품목이 없습니다.")
            return
        zero = [r.name for r in rows if r.amount <= 0]
        if zero and MessageBox.question(
                self, APP_TITLE, "금액이 0원인 줄이 있습니다:\n" + "\n".join(zero[:5]) + "\n\n그래도 저장할까요?"
        ) != MessageBox.Yes:
            return
        try:
            path = save_excel(rows, self.s.save_dir(), self.purpose.text())
        except PermissionError:
            MessageBox.warning(self, APP_TITLE, "저장하지 못했습니다. 같은 이름의 엑셀 파일이 열려 있으면 닫고 다시 시도해 주세요.")
            return
        except Exception as e:
            MessageBox.warning(self, APP_TITLE, f"저장하지 못했습니다.\n{e}")
            return
        self.statusBar().showMessage(f"저장했습니다: {path}", 8000)
        if self.s["open_folder_after_save"] and sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            MessageBox.information(self, APP_TITLE, f"저장했습니다.\n{path}")


def main():
    smooth.before_app()          # 윈도우에서 글자를 또렷하게 (QApplication 전에)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    theme.apply(app)
    smooth.smooth_text(app)      # 글자를 부드럽게 (창을 만들기 전에)
    win = MainWindow()
    win.show()
    smooth.install(app, win)     # 부드러운 스크롤·화면 전환
    try:  # exe로 켤 때 보이는 '켜는 중' 화면 닫기
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass
    if not win.s["privacy_notice_seen"]:
        MessageBox.information(win, "처음 사용 안내", PRIVACY_TEXT)
        win.s["privacy_notice_seen"] = True
        win.s.save()
        if not win.s.active_configs():
            win.open_settings()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
