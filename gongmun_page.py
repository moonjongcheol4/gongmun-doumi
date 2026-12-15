"""[공문 틀] 탭: 틀 버튼을 누르면 연도를 채운 공문 본문을 클립보드에 복사한다."""
from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

import gongmun


def copy_plain(text):
    """글자만 복사한다. 글꼴 정보가 없어야 붙인 글이 기안기에서 쓰던 글꼴을 따라간다."""
    data = QMimeData()
    data.setText(text)
    QApplication.clipboard().setMimeData(data)


class GongmunPage(QWidget):
    message = Signal(str)      # 아래 상태 줄에 보일 글

    def __init__(self):
        super().__init__()
        templates, problems = gongmun.load()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(self._list_card(templates, problems), 2)
        lay.addWidget(self._preview_card(), 3)

    def _list_card(self, templates, problems):
        card = QWidget(objectName="panel")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 8, 16)
        cl.setSpacing(10)
        cl.addWidget(QLabel("공문 본문 틀", objectName="step"))
        if problems:
            warn = QLabel("⚠ 틀 파일을 확인해 주세요\n" + "\n".join("• " + p for p in problems), objectName="warn")
            warn.setWordWrap(True)
            cl.addWidget(warn)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 8, 0)
        il.setSpacing(4)
        self.buttons = []
        for tpl in templates:
            b = QPushButton(tpl.name)
            b.setObjectName("template")
            b.clicked.connect(lambda _=False, t=tpl: self.use(t))
            self.buttons.append(b)
            il.addWidget(b)
            tip = QLabel(tpl.tip, objectName="hint")
            tip.setWordWrap(True)
            il.addWidget(tip)
            il.addSpacing(6)
        il.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        cl.addWidget(scroll, 1)
        return card

    def _preview_card(self):
        card = QWidget(objectName="panel")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 16)
        cl.setSpacing(10)
        self.banner = QLabel("왼쪽에서 틀을 누르면 바로 복사돼요", objectName="banner")
        self.banner.setAlignment(Qt.AlignCenter)
        self.banner.setWordWrap(True)
        cl.addWidget(self.banner)
        self.title = QLabel("복사한 내용", objectName="step")
        cl.addWidget(self.title)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("복사한 내용이 여기에 보여요.")
        cl.addWidget(self.preview, 1)
        cl.addWidget(QLabel("○○ 자리는 붙여넣은 뒤에 직접 채워 주세요.", objectName="hint"))
        return card

    def use(self, tpl):
        lines = gongmun.fill(tpl)
        copy_plain(gongmun.to_text(lines))
        self.banner.setText("✓ 복사했어요! 기안기 본문을 누르고 Ctrl+V")
        self.banner.setObjectName("bannerOk")
        self.banner.style().unpolish(self.banner)
        self.banner.style().polish(self.banner)
        self.title.setText(f"복사한 내용: {tpl.name}")
        self.preview.setPlainText("\n".join(lines))
        self.message.emit(f"복사됨! 기안기 본문을 누르고 Ctrl+V ({tpl.name})")
