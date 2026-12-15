"""[공문(AI)] 탭: 틀 + 메모 + 관련 공문 사진(최대 3장) → AI가 쓴 제목·본문 미리보기 → 복사.

지시문과 답 검사는 ai_writer.py, AI 회사 연결은 ai_client.ask 가 한다.
"""
import os
import re

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

import ai_client
import ai_writer
import gongmun
import privacy
import theme
from gongmun_page import copy_plain
from ui_common import qimage_to_jpeg, run_in_thread

WRITE_TEXT = "AI로 공문 쓰기"
PHOTO_NOTE = "학생 이름·연락처가 보이면 가리고 캡처하세요. (사진 최대 3장, PDF는 안 돼요)"


def ask_job(configs, prompt, images, facts, progress=None):
    return ai_client.ask(configs, prompt, images, check=ai_writer.make_check(facts), progress=progress)


def clip_is_image(md):
    """Ctrl+V를 사진으로 붙일지. 캡처 도구는 사진과 함께 글자(파일 이름 등)도 넣어서 글자가 있어도 사진으로 본다.
    단 한글·워드에서 글을 복사한 것(서식 있는 글)은 글자로 붙인다."""
    if not md or not md.hasImage():
        return False
    doc_formats = ("rich text", "hwp", "hancom", "text/html")
    if md.hasText() and md.text().strip() and any(k in f.lower() for f in md.formats() for k in doc_formats):
        return bool(re.fullmatch(r"(?i)\S*\.(png|jpe?g|bmp|gif)",
                                 md.text().strip().replace("\\", "/").split("/")[-1]))
    return True


class PhotoStrip(QFrame):
    """작은 사진 줄. 사진마다 [빼기] 버튼이 있다."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("photos")
        self.images = []               # [(QImage, 이름)]
        self.setFixedHeight(128)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(10, 8, 10, 8)
        self._redraw()

    def add(self, img, name):
        if len(self.images) >= ai_client.ASK_MAX_IMAGES:
            return False
        self.images.append((img, name))
        self._redraw()
        return True

    def remove(self, i):
        del self.images[i]
        self._redraw()

    def _redraw(self):
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        if not self.images:
            empty = QLabel("관련 공문을 캡처한 뒤 Ctrl+V\n또는 사진 파일을 끌어다 놓기", objectName="hint")
            empty.setAlignment(Qt.AlignCenter)
            self.lay.addWidget(empty, 1)
        for i, (img, name) in enumerate(self.images):
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(4)
            thumb = QLabel()
            thumb.setAlignment(Qt.AlignCenter)
            thumb.setPixmap(QPixmap.fromImage(img).scaled(QSize(110, 70), Qt.KeepAspectRatio,
                                                          Qt.SmoothTransformation))
            thumb.setToolTip(name)
            v.addWidget(thumb, 1)
            x = QPushButton("빼기")
            x.setObjectName("small")
            x.clicked.connect(lambda _=False, k=i: self.remove(k))
            v.addWidget(x)
            self.lay.addWidget(box)
        if self.images:
            self.lay.addStretch(1)
        self.changed.emit()


class AIPage(QWidget):
    needSettings = Signal()      # API 키가 없을 때 설정 창을 열어 달라는 신호

    def __init__(self, settings):
        super().__init__()
        self.s = settings
        self.busy = False
        self.sent_images = 0
        self.templates, self.problems = gongmun.load()
        self.setAcceptDrops(True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(self._input_card(), 2)
        lay.addWidget(self._result_card(), 3)
        self._update_buttons()
        if self.problems:
            self._say("틀 파일을 확인해 주세요: " + self.problems[0], theme.ERROR)

    # ---------------- 화면 ----------------
    def _input_card(self):
        card = QWidget(objectName="panel")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 16)
        cl.setSpacing(8)
        cl.addWidget(QLabel("① 틀 고르고 메모 쓰기", objectName="step"))
        self.tpl = QComboBox()
        for t in self.templates:
            self.tpl.addItem(t.name)
        self.tpl.setCurrentIndex(max(self.tpl.findText(self.s["ai_template"] or ""), 0))
        self.tpl_tip = QLabel("", objectName="hint")
        self.tpl_tip.setWordWrap(True)
        self._show_tip()
        self.tpl.currentIndexChanged.connect(self._show_tip)
        self.tpl.activated.connect(self._remember_template)
        cl.addWidget(self.tpl)
        cl.addWidget(self.tpl_tip)
        cl.addWidget(QLabel("메모", objectName="rowTitle"))
        self.memo = QPlainTextEdit()
        self.memo.setPlaceholderText("예: 흡연예방교육 5/11 5교시 전교생 외부 강사 시청각 교육")
        self.memo.setMinimumHeight(80)
        self.memo.setAcceptDrops(False)             # 사진을 메모 칸에 놓아도 탭이 받게
        self.memo.textChanged.connect(self._update_buttons)
        self.memo.installEventFilter(self)          # 메모 칸에서 Ctrl+V로 사진 붙이기
        cl.addWidget(self.memo, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("관련 공문 사진", objectName="rowTitle"))
        row.addStretch(1)
        for text, fn in (("파일 선택", self._pick_files), ("붙여넣기", self.paste_image)):
            b = QPushButton(text)
            b.setObjectName("small")
            b.clicked.connect(fn)
            row.addWidget(b)
        cl.addLayout(row)
        self.photos = PhotoStrip()
        self.photos.changed.connect(self._update_buttons)
        cl.addWidget(self.photos)
        note = QLabel(PHOTO_NOTE, objectName="photoNote")
        note.setWordWrap(True)
        cl.addWidget(note)
        self.write_btn = QPushButton(WRITE_TEXT)
        self.write_btn.setObjectName("primary")
        self.write_btn.clicked.connect(self.write)
        cl.addWidget(self.write_btn)
        self.progress = QLabel("")
        self.progress.setWordWrap(True)
        cl.addWidget(self.progress)
        return card

    def _result_card(self):
        card = QWidget(objectName="panel")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 16)
        cl.setSpacing(8)
        cl.addWidget(QLabel("② 확인하고 복사 (직접 고칠 수 있어요)", objectName="step"))
        row = QHBoxLayout()
        row.addWidget(QLabel("제목"))
        self.title = QLineEdit()
        self.title.textChanged.connect(self._update_buttons)
        row.addWidget(self.title, 1)
        self.title_btn = QPushButton("제목 복사")
        self.title_btn.clicked.connect(self._copy_title)
        row.addWidget(self.title_btn)
        cl.addLayout(row)
        self.preview = QPlainTextEdit()
        self.preview.setPlaceholderText("AI가 쓴 본문이 여기에 나와요.")
        self.preview.textChanged.connect(self._update_buttons)
        cl.addWidget(self.preview, 1)
        self.notes = QLabel("", objectName="warn")
        self.notes.setTextFormat(Qt.PlainText)
        self.notes.setWordWrap(True)
        self.notes.hide()
        cl.addWidget(self.notes)
        self.banner = QLabel("", objectName="bannerOk")
        self.banner.setAlignment(Qt.AlignCenter)
        self.banner.setWordWrap(True)
        self.banner.hide()
        cl.addWidget(self.banner)
        self.copy_btn = QPushButton("본문 복사")
        self.copy_btn.clicked.connect(self._copy_body)
        cl.addWidget(self.copy_btn, 0, Qt.AlignRight)
        return card

    def _show_tip(self):
        i = self.tpl.currentIndex()
        self.tpl_tip.setText(self.templates[i].tip if 0 <= i < len(self.templates) else "")

    def _remember_template(self):
        self.s["ai_template"] = self.tpl.currentText()
        self._save_settings()

    def _save_settings(self):
        try:
            self.s.save()
        except OSError:
            pass   # 저장하지 못해도 지금 쓰는 데는 문제없다

    def _update_buttons(self):
        if not hasattr(self, "copy_btn"):     # 화면을 만드는 중
            return
        has_input = bool(self.memo.toPlainText().strip() or self.photos.images)
        self.write_btn.setEnabled(bool(self.templates) and has_input and not self.busy)
        self.copy_btn.setEnabled(bool(self.preview.toPlainText().strip()))
        self.title_btn.setEnabled(bool(self.title.text().strip()))
        self.banner.hide()                    # 내용을 고쳤으면 '복사했어요'가 더는 맞지 않음

    def _say(self, text, color=theme.SUB):
        self.progress.setStyleSheet(f"color: {color};")
        self.progress.setText(text)

    # ---------------- 사진 ----------------
    def eventFilter(self, obj, e):
        if obj is self.memo and e.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            # 한글 입력 상태에서도 잡히게 V 키(0x56)로도 확인
            ctrl_v = bool(e.modifiers() & Qt.ControlModifier) and (e.key() == Qt.Key_V or e.nativeVirtualKey() == 0x56)
            if (ctrl_v or e.matches(QKeySequence.Paste)) and clip_is_image(QApplication.clipboard().mimeData()):
                if e.type() == QEvent.KeyPress:
                    self.paste_image()
                e.accept()
                return True
        return super().eventFilter(obj, e)

    def _add_image(self, img, name):
        if img.isNull():
            self._say("사진으로 읽을 수 없는 파일이에요. (PNG·JPG 같은 사진만 돼요)", theme.ERROR)
        elif not self.photos.add(img, name):
            self._say(f"사진은 {ai_client.ASK_MAX_IMAGES}장까지만 넣을 수 있어요.", theme.ERROR)

    def _add_files(self, paths):
        for p in paths:
            self._add_image(QImage(p), os.path.basename(p))

    def _pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "관련 공문 사진", "",
                                                "사진 (*.png *.jpg *.jpeg *.bmp *.webp *.gif)")
        self._add_files(paths)

    def paste_image(self):
        md = QApplication.clipboard().mimeData()
        if md.hasImage():
            self._add_image(QImage(md.imageData()), "캡처")
        elif any(u.isLocalFile() for u in md.urls()):
            self._add_files([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        else:
            self._say("클립보드에 사진이 없어요. 캡처(Win+Shift+S)한 뒤 다시 해 주세요.", theme.ERROR)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        if md.hasUrls():
            self._add_files([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        elif md.hasImage():
            self._add_image(QImage(md.imageData()), "끌어 놓은 사진")
        e.acceptProposedAction()

    # ---------------- 쓰기 ----------------
    def write(self):
        memo = self.memo.toPlainText()
        found = privacy.find(memo)
        if found:                                  # 보내기 전에 막는다
            self._say("보내지 않았어요. 메모에 개인정보가 있어요: " + ", ".join(found)
                      + "\n지우고 다시 눌러 주세요.", theme.ERROR)
            return
        configs = self.s.text_configs()
        if not configs:
            self._say("설정에서 API 키를 먼저 넣어 주세요.", theme.ERROR)
            self.needSettings.emit()
            return
        images = [("image/jpeg", qimage_to_jpeg(img)) for img, _ in self.photos.images]
        prompt, facts = ai_writer.prepare(self.templates[self.tpl.currentIndex()], memo, len(images))
        self.sent_images = len(images)
        self.busy = True
        self.write_btn.setText("AI가 쓰는 중…")
        self._update_buttons()
        self._say("AI에게 보내는 중…")
        run_in_thread(self, ask_job, (configs, prompt, images, facts), self._done, self._fail,
                      on_progress=self._say)

    def _finish(self):
        self.busy = False
        self.write_btn.setText(WRITE_TEXT)
        self._update_buttons()

    def _done(self, out):
        for provider, picked in out["new_models"].items():
            self.s.set_text_model(provider, picked)
        if out["new_models"]:
            self._save_settings()
        r = ai_writer.tidy(out["data"], self.sent_images)
        self.title.setText(r["title"])
        self.preview.setPlainText("\n".join(r["lines"]))
        self.notes.setText("⚠ 확인해 주세요\n" + "\n".join("• " + n for n in r["notes"]))
        self.notes.setVisible(bool(r["notes"]))
        self._finish()
        self._say(f"{ai_client.short_name(out['provider'])}가 썼어요. 내용을 확인한 뒤 복사해 주세요.", theme.ACCENT)

    def _fail(self, msg):
        self._finish()
        self._say(msg, theme.ERROR)

    # ---------------- 복사 ----------------
    def _copied(self, text):
        self.banner.setText(text)
        self.banner.show()

    def _copy_title(self):
        copy_plain(self.title.text().strip())
        self._copied("✓ 제목을 복사했어요!")

    def _copy_body(self):
        lines = [l.rstrip() for l in self.preview.toPlainText().split("\n")]
        copy_plain(gongmun.to_text(lines))
        self._copied("✓ 복사했어요! 기안기 본문을 누르고 Ctrl+V")
