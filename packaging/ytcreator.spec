# PyInstaller spec: one-folder Windows program "YTCreator.exe" (no console), no Python or Node needed.
# Build with scripts\build.ps1 (it builds the interface and the icon first).
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
BACKEND = ROOT / "backend"
APP = BACKEND / "app"

datas = [
    (str(APP / "agents" / "prompts"), "app/agents/prompts"),
    (str(APP / "db" / "migrations"), "app/db/migrations"),  # alembic reads migration files from disk
    (str(BACKEND / "alembic.ini"), "."),
    (str(APP / "desktop" / "assets"), "app/desktop/assets"),
    (str(APP / "services" / "imagegen_worker.py"), "app/services"),  # run by the add-on's own Python
    (str(APP / "workers"), "app/workers"),  # stage 7: voice and avatar workers, run by the add-on's own Python
    (str(APP / "premiere_panel"), "app/premiere_panel"),  # served as a .ccx for Premiere Pro
    (str(ROOT / "frontend" / "dist"), "frontend_dist"),
]
binaries = []
hiddenimports = collect_submodules("app") + collect_submodules("uvicorn") + ["webview.platforms.edgechromium", "pystray._win32"]

# yt-dlp is shipped as plain source files (not inside the archive) so a newer downloaded copy
# (app.services.updater) placed first on sys.path can replace it.
datas += collect_data_files("yt_dlp", include_py_files=True)
hiddenimports += ["certifi", "requests", "websockets", "urllib3", "http.cookiejar", "xml.etree.ElementTree"]

for pkg in ("faster_whisper", "ctranslate2", "onnxruntime", "av", "tokenizers", "webview", "fpdf", "docx", "tiktoken"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(BACKEND)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["yt_dlp", "tkinter", "pytest", "mypy", "ruff", "IPython", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="YTCreator",
    icon=str(APP / "desktop" / "assets" / "ytcreator.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="YTCreator", upx=False)
