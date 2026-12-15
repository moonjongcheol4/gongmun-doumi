"""여러 탭이 함께 쓰는 화면 도구: 사진을 JPG로 바꾸기, 화면이 멈추지 않게 뒤에서 일 시키기."""
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, Qt, QThread, Signal
from PySide6.QtGui import QImage, QPainter

import ai_client

MAX_WIDTH = 2000


def qimage_to_jpeg(img: QImage) -> bytes:
    """AI로 보낼 사진: 너무 크면 줄이고, 용량이 작은 JPG로 바꿔 빨리 보낸다."""
    if img.width() > MAX_WIDTH:
        img = img.scaledToWidth(MAX_WIDTH, Qt.SmoothTransformation)
    if img.hasAlphaChannel():                  # JPG는 투명이 없어서 흰 바탕에 그린다
        bg = QImage(img.size(), QImage.Format_RGB32)
        bg.fill(Qt.white)
        p = QPainter(bg)
        p.drawImage(0, 0, img)
        p.end()
        img = bg
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPG", 90)
    return bytes(ba)


# ------------------------------------------------------------------
# 백그라운드 작업 (화면이 멈추지 않게)
# ------------------------------------------------------------------
class Worker(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, fn, *args, with_progress=False):
        super().__init__()
        self.fn, self.args, self.with_progress = fn, args, with_progress

    def run(self):
        try:
            if self.with_progress:
                self.done.emit(self.fn(*self.args, progress=self.progress.emit))
            else:
                self.done.emit(self.fn(*self.args))
        except ai_client.AIError as e:
            self.failed.emit(str(e))
        except Exception as e:  # 예상 못한 오류
            self.failed.emit(f"예상하지 못한 오류가 났습니다.\n{type(e).__name__}: {e}")


def run_in_thread(owner, fn, args, on_done, on_fail, on_progress=None):
    thread = QThread(owner)
    worker = Worker(fn, *args, with_progress=on_progress is not None)
    worker.moveToThread(thread)
    if on_progress:
        worker.progress.connect(on_progress)
    thread.started.connect(worker.run)
    worker.done.connect(on_done)
    worker.failed.connect(on_fail)
    worker.done.connect(thread.quit)
    worker.failed.connect(thread.quit)
    thread.finished.connect(worker.deleteLater)
    thread.finished.connect(thread.deleteLater)
    owner._jobs = getattr(owner, "_jobs", []) + [(thread, worker)]
    thread.start()
