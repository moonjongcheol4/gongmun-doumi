"""한결 공문 겉모습 (색·글꼴·안내 창). 기준 문서: 디자인규칙.md"""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

import samtheme
from excel_out import resource_path

# ---------------- 색 ----------------
MAIN = "#2C3E66"          # 공문 대표색 (남색): 주요 버튼, 선택된 탭 밑줄
MAIN_HOVER = "#28385C"    # 대표색을 약 10% 어둡게
BG = "#F3F4F1"
CARD = "#FFFFFF"
BORDER = "#E1E3DD"
TEXT = "#2B302E"
SUB = "#5C6360"   # 바탕 위에서도 대비 4.5:1 이상
ACCENT = "#2F6F5E"        # 공통 강조 (초록)
ACCENT_BG = "#E4EFEA"     # 마우스를 올린 버튼, 선택된 줄
ALERT = "#8F4E00"   # 연한 주황 위 대비 5.7:1
ALERT_BG = "#FCEFD9"
ERROR = "#C0392B"

INPUT_FONT = "맑은 고딕"   # 입력칸·표·목록
jua = INPUT_FONT          # 화면 글꼴 이름. load_fonts()가 한결 글꼴이나 내장 주아체로 바꾼다


def load_fonts():
    """화면 글꼴: 한결에서 고른 글꼴 → 없으면 프로그램 안에 든 주아체 → 그것도 안 되면 맑은 고딕."""
    global jua
    name, _ = samtheme.load_font()
    if name:
        jua = name
        return jua
    font_id = QFontDatabase.addApplicationFont(resource_path("assets", "Jua-Regular.ttf"))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    if families:
        jua = families[0]
    return jua


def _style():
    check = resource_path("assets", "check.png").replace(os.sep, "/")
    arrow = resource_path("assets", "arrow.png").replace(os.sep, "/")
    # 주아체는 글자가 줄 높이보다 조금 위로 나와서, QLabel 위에 여백이 없으면 윗부분이 잘린다.
    # 또 굵기가 하나뿐이라 굵게(bold)를 쓰지 않고 크기로 구분한다.
    return f"""
* {{ font-family: '{jua}', '{INPUT_FONT}'; font-size: 10.5pt; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QLabel {{ padding-top: 2px; qproperty-indent: 0; }}
QWidget#panel {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 14px; }}
QWidget#subpanel {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 14px; }}
QLabel#appTitle {{ font-size: 20pt; }}
QLabel#appSub {{ color: {SUB}; font-size: 10pt; }}
QLabel#step, QLabel#total, QLabel#msgTitle {{ font-size: 13pt; }}
QLabel#photoNote {{ color: {ALERT}; font-size: 9pt; }}
QLabel#banner, QLabel#bannerOk {{ font-size: 16pt; border-radius: 6px; padding: 14px; }}
QLabel#banner {{ background: {BG}; color: {SUB}; }}
QLabel#bannerOk {{ background: {ACCENT_BG}; color: {ACCENT}; }}
QLabel#rowTitle {{ font-size: 11pt; }}
QLabel#hint, QLabel#bytes, QLabel#verifyWait {{ color: {SUB}; font-size: 9pt; }}
QLabel#bytes, QLabel#bytesOver {{ padding-right: 4px; }}
QLabel#verifyOk {{ color: {ACCENT}; font-size: 9pt; }}
QLabel#bytesOver {{ color: {ERROR}; font-size: 9pt; }}
QLabel#status {{ color: {SUB}; padding: 4px 10px; border: 1px solid {BORDER}; border-radius: 6px; background: {CARD}; }}
QLabel#statusOk {{ color: {ACCENT}; padding: 4px 10px; border: 1px solid {ACCENT_BG}; border-radius: 6px; background: {ACCENT_BG}; }}
QLabel#warn {{ background: {ALERT_BG}; color: {ALERT}; border: none; border-radius: 6px; padding: 8px 10px; }}
QFrame#line {{ background: {BORDER}; border: none; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractItemView, QHeaderView, QHeaderView::section {{
    font-family: '{INPUT_FONT}'; font-size: 10pt;
}}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 8px; min-height: 22px;
    selection-background-color: {ACCENT_BG}; selection-color: {TEXT};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled {{ background: {BG}; color: {SUB}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{arrow}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {CARD}; border: 1px solid {BORDER};
    selection-background-color: {ACCENT_BG}; selection-color: {TEXT};
}}

QPushButton {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px; min-height: 24px; }}
QPushButton:hover {{ background: {ACCENT_BG}; }}
QPushButton:pressed {{ background: #CFE3DA; }}
QPushButton:focus {{ border: 1px solid {ACCENT}; }}
QPushButton:disabled {{ color: {SUB}; background: {BG}; }}
QPushButton#small {{ padding: 5px 10px; min-height: 22px; }}
QPushButton#template {{ text-align: left; padding: 8px 14px; }}
QPushButton#primary {{ background: {MAIN}; color: #FFFFFF; border: 1px solid {MAIN}; padding: 9px 18px; }}
QPushButton#primary:hover {{ background: {MAIN_HOVER}; }}
QPushButton#primary:pressed {{ background: #1F2D4B; }}
QPushButton#primary:disabled {{ background: {SUB}; border-color: {SUB}; color: #FFFFFF; }}

QTableWidget {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 6px; gridline-color: {BORDER};
    selection-background-color: {ACCENT_BG}; selection-color: {TEXT}; alternate-background-color: #FAFAF8;
}}
QTableWidget QLineEdit {{ padding: 0 4px; border-radius: 0; }}
QHeaderView {{ background: {CARD}; }}
QHeaderView::section {{
    background: {BG}; border: none; border-right: 1px solid {BORDER}; border-bottom: 1px solid {BORDER}; padding: 6px;
}}
QHeaderView::section:vertical {{ color: {SUB}; padding: 0 6px; }}
QTableCornerButton::section {{ background: {BG}; border: none; }}
QListWidget#drop {{ background: {BG}; border: 2px dashed {BORDER}; border-radius: 14px; }}
QFrame#photos {{ background: {BG}; border: 2px dashed {BORDER}; border-radius: 14px; }}
QListWidget#drop[hover="true"] {{ border: 2px dashed {ACCENT}; background: {ACCENT_BG}; }}

QTabWidget::pane {{ border: none; border-top: 1px solid {BORDER}; }}
QTabWidget::tab-bar {{ left: 4px; }}
QTabBar {{ font-size: 13pt; }}
QTabBar::tab {{
    background: transparent; color: {SUB}; font-size: 13pt; padding: 6px 14px;
    border: none; border-bottom: 3px solid transparent; margin-right: 6px;
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 3px solid {MAIN}; }}

QMenu {{ background: {CARD}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_BG}; }}
QMenu::item:disabled {{ color: {SUB}; }}
QToolTip {{ background: {CARD}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #C9CDC5; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #B9BEB6; border-radius: 4px; background: {CARD}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{check}"); }}
QSplitter::handle {{ background: transparent; }}
QStatusBar {{ color: {SUB}; font-size: 9pt; }}
"""


def apply(app):
    """글꼴·색을 프로그램 전체에 적용한다. 창을 만들기 전에 한 번 부른다."""
    load_fonts()
    app.setStyle("Fusion")
    app.setFont(QFont(jua, 10))
    # 윈도우가 어두운 모드여도 같은 색으로 보이게 기본 색을 정해 둔다
    pal = QPalette()
    for role, color in (
            (QPalette.Window, BG), (QPalette.WindowText, TEXT), (QPalette.Base, CARD),
            (QPalette.AlternateBase, BG), (QPalette.Text, TEXT), (QPalette.Button, CARD),
            (QPalette.ButtonText, TEXT), (QPalette.Highlight, ACCENT_BG), (QPalette.HighlightedText, TEXT),
            (QPalette.PlaceholderText, "#9AA09D"), (QPalette.ToolTipBase, CARD), (QPalette.ToolTipText, TEXT)):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(_style())


# ---------------- 안내 창 ----------------
class MessageBox(QDialog):
    """윈도우 기본 안내 창 대신 쓰는 같은 모양의 창. 쓰는 방법은 QMessageBox와 같다."""
    Ok, Yes, No = QMessageBox.Ok, QMessageBox.Yes, QMessageBox.No
    Save, Discard, Cancel = QMessageBox.Save, QMessageBox.Discard, QMessageBox.Cancel
    # (버튼, 글자) - 왼쪽부터 보이는 순서. 맨 앞 버튼이 주요 버튼이고 Enter로 눌린다.
    LABELS = ((Ok, "확인"), (Yes, "예"), (Save, "저장"), (Discard, "저장 안 함"), (No, "아니요"), (Cancel, "취소"))

    def __init__(self, parent, title, text, buttons, warning=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        # 창을 그냥 닫거나 Esc를 누르면 '취소 > 아니요 > 확인' 순서로 있는 것을 고른 셈 친다
        self.result_button = next(b for b in (self.Cancel, self.No, self.Ok) if buttons & b)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(12)
        head = QLabel(title, objectName="msgTitle")
        head.setTextFormat(Qt.PlainText)
        if warning:
            head.setStyleSheet(f"color: {ALERT};")
        lay.addWidget(head)
        body = QLabel(text)
        body.setTextFormat(Qt.PlainText)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)   # 오류 내용을 복사할 수 있게
        body.ensurePolished()
        widest = max(body.fontMetrics().horizontalAdvance(line) for line in text.split("\n"))
        body.setFixedWidth(min(max(widest + 8, 280), 560))
        lay.addWidget(body)
        row = QHBoxLayout()
        row.addStretch(1)
        first = True
        for button, label in self.LABELS:
            if not buttons & button:
                continue
            b = QPushButton(label)
            b.setMinimumWidth(84)
            b.setAutoDefault(first)
            if first:
                b.setObjectName("primary")
                b.setDefault(True)
                b.setFocus()
            b.clicked.connect(lambda _=False, v=button: self._choose(v))
            row.addWidget(b)
            first = False
        lay.addLayout(row)
        lay.setSizeConstraint(QVBoxLayout.SetFixedSize)

    def _choose(self, button):
        self.result_button = button
        self.accept()

    @classmethod
    def _show(cls, parent, title, text, buttons, warning=False):
        box = cls(parent, title, text, buttons, warning)
        box.exec()
        box.deleteLater()
        return box.result_button

    @classmethod
    def information(cls, parent, title, text):
        return cls._show(parent, title, text, cls.Ok)

    @classmethod
    def warning(cls, parent, title, text):
        return cls._show(parent, title, text, cls.Ok, warning=True)

    @classmethod
    def question(cls, parent, title, text, buttons=QMessageBox.Yes | QMessageBox.No):
        return cls._show(parent, title, text, buttons)
