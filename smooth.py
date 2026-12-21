"""부드러운 화면 모음 (애플 'Designing Fluid Interfaces' 참고) - PDF·공문 공통

쓰는 법
    import smooth
    smooth.before_app()          # QApplication을 만들기 '전'에 한 번
    app = QApplication(sys.argv)
    ...
    win.show()
    smooth.install(app, win)     # 창을 띄운 '뒤'에 한 번

하는 일
    1. 글자 또렷하게: 윈도우에서 Qt 6.8부터 바뀐 글자 그리기(DirectWrite) 대신, 윈도우 기본 프로그램과
       같은 방식(GDI·ClearType)으로 그린다. 작은 한글 글씨가 울퉁불퉁하게 보이던 것을 막는다.
    2. 휠 스크롤 부드럽게: 휠 한 칸에 '툭' 뛰지 않고 짧게 미끄러지듯 움직인다. 굴리는 중에 또 굴리면
       멈추지 않고 이어서 간다(끊기지 않음). 터치패드처럼 원래 부드럽게 오는 스크롤은 그대로 둔다.
    3. 화면(탭·페이지) 바뀔 때: 처음 열 때 버벅이지 않게 미리 준비해 두고, 아주 짧게 스르륵 나타나게 한다.
    윈도우 설정에서 '애니메이션 효과'를 끈 컴퓨터는 2·3의 움직임을 쓰지 않는다.
"""
import os
import sys

from PySide6.QtCore import QEasingCurve, QEvent, QObject, Qt, QTimer, QVariantAnimation
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QApplication, QGraphicsOpacityEffect,
                               QPlainTextEdit, QStackedWidget, QWidget)

SCROLL_MS = 220      # 휠 한 번에 미끄러지는 시간
FADE_MS = 140        # 화면이 바뀔 때 나타나는 시간


def before_app():
    """QApplication을 만들기 전에 부른다: 윈도우에서 글자를 GDI(ClearType)로 그리게 한다."""
    if sys.platform.startswith("win") and not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "windows:fontengine=gdi"


def motion_ok() -> bool:
    """윈도우 '애니메이션 효과'가 켜져 있는지 (끈 컴퓨터는 움직임을 쓰지 않는다)."""
    if not sys.platform.startswith("win"):
        return True
    try:
        import ctypes
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)   # SPI_GETCLIENTAREAANIMATION
        return bool(on.value)
    except Exception:
        return True


class _SmoothWheel(QObject):
    """휠을 굴리면 스크롤 막대를 목표 자리까지 짧게 미끄러지듯 옮긴다."""

    def __init__(self, parent):
        super().__init__(parent)
        self._anims = {}    # 스크롤 막대 → (움직임, 목표)

    def eventFilter(self, obj, ev):
        if ev.type() != QEvent.Wheel:
            return False
        area = obj.parent() if isinstance(obj, QWidget) else None
        if not isinstance(area, QAbstractScrollArea) or obj is not area.viewport() or isinstance(area, QPlainTextEdit):
            return False                       # 글 상자(줄 단위)는 원래대로
        if ev.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier | Qt.AltModifier):
            return False                       # Ctrl+휠(확대) 같은 것은 원래대로
        if not ev.pixelDelta().isNull() or ev.phase() not in (Qt.NoScrollPhase, Qt.ScrollUpdate):
            return False                       # 터치패드 등 원래 부드러운 스크롤은 그대로
        dy = ev.angleDelta().y()
        bar = area.verticalScrollBar()
        if dy == 0 or bar is None or bar.maximum() <= bar.minimum():
            return False
        lines = QApplication.wheelScrollLines() or 3
        step = min(max(bar.singleStep(), 16), 40) * lines
        running = self._anims.get(bar)
        start_from = running[1] if running and running[0].state() == QVariantAnimation.Running else bar.value()
        target = max(bar.minimum(), min(bar.maximum(), int(round(start_from - dy / 120 * step))))
        if target == bar.value() and not running:
            return True
        if running:
            running[0].stop()
        anim = QVariantAnimation(bar)
        anim.setDuration(SCROLL_MS)
        anim.setEasingCurve(QEasingCurve.OutCubic)    # 빠르게 출발해서 부드럽게 멈춤 (튕기지 않음)
        anim.setStartValue(bar.value())
        anim.setEndValue(target)
        anim.valueChanged.connect(lambda v, b=bar: b.setValue(int(v)))
        anim.finished.connect(lambda b=bar: self._anims.pop(b, None))
        self._anims[bar] = (anim, target)
        anim.start()
        return True


def _fade_in(page: QWidget):
    """새로 보이는 화면을 아주 짧게 스르륵 나타나게 한다. 끝나면 효과를 떼어 가볍게 둔다."""
    if page is None or page.graphicsEffect() is not None:
        return
    eff = QGraphicsOpacityEffect(page)
    eff.setOpacity(0.0)
    page.setGraphicsEffect(eff)
    anim = QVariantAnimation(page)
    anim.setDuration(FADE_MS)
    anim.setEasingCurve(QEasingCurve.OutCubic)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.valueChanged.connect(lambda v: eff.setOpacity(float(v)))

    def done():
        if page.graphicsEffect() is eff:
            page.setGraphicsEffect(None)
    anim.finished.connect(done)
    anim.start(QVariantAnimation.DeleteWhenStopped)


def _prepare(win: QWidget):
    """숨어 있는 화면들을 미리 꾸며 두어서, 처음 열 때 멈칫하지 않게 한다."""
    for stack in win.findChildren(QStackedWidget):
        for i in range(stack.count()):
            stack.widget(i).ensurePolished()


def install(app: QApplication, win: QWidget):
    """창을 띄운 뒤에 부른다."""
    for view in win.findChildren(QAbstractItemView):     # 목록·표는 칸 단위 대신 픽셀 단위로 스크롤
        view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        view.verticalScrollBar().setSingleStep(24)
    QTimer.singleShot(200, lambda: _prepare(win))
    if not motion_ok():
        return
    app._smooth_wheel = _SmoothWheel(app)
    app.installEventFilter(app._smooth_wheel)
    for stack in win.findChildren(QStackedWidget):
        stack.currentChanged.connect(lambda i, s=stack: _fade_in(s.widget(i)))
