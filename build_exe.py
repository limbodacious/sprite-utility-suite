"""Build the Windows .exe (SpriteUtilitySuite.exe in the repo root) with PyInstaller.

    .venv\Scripts\python -m pip install -r requirements-dev.txt
    .venv\Scripts\python build_exe.py
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
ICON = os.path.join(HERE, "spritesuite", "assets", "icon.ico")

# Qt parts the app doesn't use; leaving them out keeps the .exe much smaller.
UNUSED = ["QtWebEngineCore", "QtWebEngineWidgets", "QtWebEngineQuick", "Qt3DCore", "Qt3DRender",
          "QtQuick", "QtQml", "QtQuick3D", "QtCharts", "QtDataVisualization", "QtPdf",
          "QtPdfWidgets", "QtSql", "QtTest", "QtBluetooth", "QtNfc", "QtPositioning",
          "QtLocation", "QtSensors", "QtSerialPort", "QtWebSockets", "QtDesigner", "QtHelp",
          "QtOpenGL", "QtOpenGLWidgets", "QtSvg", "QtSvgWidgets", "QtNetworkAuth",
          "QtRemoteObjects", "QtScxml", "QtTextToSpeech", "QtSpatialAudio", "QtGraphs",
          "QtHttpServer", "QtWebChannel", "QtWebView", "QtXml", "QtConcurrent", "QtDBus",
          "QtStateMachine", "QtUiTools", "QtAxContainer", "QtPrintSupport", "QtMultimedia",
          "QtNetwork"]


def main():
    cmd = [sys.executable, "-m", "PyInstaller", "run.py", "--name", "SpriteUtilitySuite",
           "--onefile", "--windowed", "--noconfirm", "--clean", "--icon", ICON,
           "--add-data", f"{ICON}{os.pathsep}spritesuite/assets",
           "--exclude-module", "numpy", "--exclude-module", "tkinter",
           "--distpath", HERE, "--workpath", BUILD, "--specpath", BUILD]
    for mod in UNUSED:
        cmd += ["--exclude-module", f"PySide6.{mod}"]
    subprocess.run(cmd, check=True)
    print("Built", os.path.join(HERE, "SpriteUtilitySuite.exe"))


if __name__ == "__main__":
    main()
