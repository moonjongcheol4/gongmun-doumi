# -*- mode: python ; coding: utf-8 -*-
# exe 만드는 설계도. build.bat 이 이 파일로 dist\GongmunDoumi.exe 를 만든다.
import os

# 이 프로그램이 쓰지 않는 파이썬 모듈.
# numpy·onnxruntime·pymupdf.layout 등은 pymupdf 에, PIL·lxml·numpy 는 openpyxl 에 '있으면 쓰는' 부품으로 딸려 온다.
UNUSED = ["numpy", "PIL", "lxml", "onnxruntime", "networkx", "tabulate", "psutil", "yaml",
          "pymupdf.layout", "pymupdf4llm", "fontTools", "brotli", "tkinter"]
UNUSED += ["PySide6." + m for m in (
    "QtNetwork", "QtQml", "QtQuick", "QtQuickWidgets", "QtQuick3D", "QtWebEngineCore", "QtWebEngineWidgets",
    "QtWebChannel", "QtMultimedia", "QtMultimediaWidgets", "QtPdf", "QtPdfWidgets", "QtSvg", "QtSvgWidgets",
    "QtOpenGL", "QtOpenGLWidgets", "QtCharts", "QtDataVisualization", "QtSql", "QtTest", "QtBluetooth",
    "Qt3DCore", "Qt3DRender", "Qt3DExtras", "Qt3DInput", "Qt3DAnimation", "Qt3DLogic")]

# 모듈을 빼도 Qt 플러그인 때문에 따라 들어오는 파일. 화면 그리기에는 Core·Gui·Widgets 만 쓴다.
DROP_DLL = {n.lower() + ".dll" for n in (
    "opengl32sw", "Qt6Quick", "Qt6Qml", "Qt6QmlModels", "Qt6QmlMeta", "Qt6QmlWorkerScript", "Qt6Pdf", "Qt6Svg",
    "Qt6Network", "Qt6OpenGL", "Qt6VirtualKeyboard")}
KEEP_PLUGIN = {"qwindows.dll", "qmodernwindowsstyle.dll", "qjpeg.dll", "qwebp.dll", "qgif.dll", "qico.dll"}


def needed(entry):
    path = entry[0].replace("\\", "/").lower()
    name = path.rsplit("/", 1)[-1]
    if path.startswith("pyside6/"):
        if name in DROP_DLL or "/translations/" in path:
            return False
        if "/plugins/" in path:
            return name in KEEP_PLUGIN
    return not path.startswith(("pymupdf/layout/", "pymupdf/mupdf-devel/"))


a = Analysis(
    ["main.py"],
    datas=[("template", "template"), ("assets", "assets"), ("data", "data"), ("icon.ico", ".")],
    excludes=UNUSED,
)
a.binaries = [e for e in a.binaries if needed(e)]
a.datas = [e for e in a.datas if needed(e)]
pyz = PYZ(a.pure)

try:
    splash = Splash("splash.png", binaries=a.binaries, datas=a.datas, always_on_top=True)
    extra = [splash, splash.binaries]
except (Exception, SystemExit) as e:      # '켜는 중' 화면을 만들 수 없는 컴퓨터에서는 그것만 빼고 만든다
    print("켜는 중 화면 없이 만듭니다:", e)
    extra = []

exe = EXE(pyz, a.scripts, a.binaries, a.datas, *extra, [],
          name="GongmunDoumi", icon=["icon.ico"], console=False, upx=False)
