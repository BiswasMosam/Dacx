# PyInstaller recipe for Dacx.exe: one file, no console, the Dacx icon.
# Build from desktop/:  ..\..\.venv\Scripts\python.exe -m PyInstaller dacx.spec --noconfirm
# The result is dist\Dacx.exe. Settings live in %APPDATA%\Dacx, as before.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [("dacx/assets", "dacx/assets")]
datas += collect_data_files("customtkinter")          # its themes (json)

hidden = []
for pkg in ("winrt", "pystray", "screen_brightness_control", "pycaw", "comtypes"):
    hidden += collect_submodules(pkg)

a = Analysis(
    ["main.py"],
    pathex=["."],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tests", "pytest", "IPython", "matplotlib", "numpy"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Dacx",
    icon="dacx/assets/dacx.ico",
    version="version_info.txt",       # name, version and publisher in Properties
    console=False,
    upx=False,
)
