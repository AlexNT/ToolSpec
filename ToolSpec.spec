# Опис збірки dist\ToolSpec_v<версія>.exe для PyInstaller. Запускати через build.ps1 або
# `python -m PyInstaller --noconfirm --clean ToolSpec.spec`.
#
# Режим onefile: один файл у dist\, який зручно копіювати. При
# старті він розпаковується в тимчасову папку (кілька секунд), але дані
# програма тримає в окремій папці даних користувача (див. toolspec/paths.py).
# console=False: без чорного вікна консолі позаду інтерфейсу.

from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
    VSVersionInfo,
)

# Збірка йде з кореня проєкту через `python -m PyInstaller`, тому пакет видно.
from toolspec.version import exe_name, version_label, windows_version

# Властивості exe (вкладка «Докладно» у Провіднику). 0422 українська мова,
# 04B0 (1200) Unicode: ті самі числа мають стояти і в таблиці, і в Translation.
_numbers = windows_version()
_version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_numbers, prodvers=_numbers),
    kids=[
        StringFileInfo([StringTable("042204B0", [
            StringStruct("FileDescription", "ToolSpec"),
            StringStruct("FileVersion", version_label()),
            StringStruct("ProductName", "ToolSpec"),
            StringStruct("ProductVersion", version_label()),
            StringStruct("OriginalFilename", exe_name()),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0422, 1200])]),
    ],
)

# Файли входу Google (лежать у git з 16.12.2026). Вони вбудовуються в exe
# і при старті читаються з sys._MEIPASS, тож поруч з exe нічого класти не
# треба. Без них збірка зупиняється: раніше exe мовчки збирався без входу
# (на ПК, де цих файлів немає), а помилку видно було лише після перенесення.
_GOOGLE_NAMES = ("google_client.json", "organization.json")
_missing = [name for name in _GOOGLE_NAMES if not Path("resources", name).is_file()]
if _missing:
    raise SystemExit("Немає файлів входу Google: " + ", ".join(
        f"resources/{name}" for name in _missing)
        + ". Скопіюйте їх з ПК, де збірка працює, і зберіть знову.")
_google_files = [(f"resources/{name}", "resources") for name in _GOOGLE_NAMES]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    # Іконка всередині exe для вікон програми (toolspec/ui/resources.py).
    datas=[("resources/toolspec.ico", "resources")] + _google_files,
    # psycopg вантажить C-реалізацію (psycopg_binary) динамічно, аналізатор
    # PyInstaller її сам не бачить.
    hiddenimports=["psycopg_binary", "psycopg_binary.pq", "psycopg_binary._psycopg"],
    hookspath=[],
    runtime_hooks=[],
    # Модулі, які програма не використовує: без них exe помітно менший.
    # psycopg тепер потрібен (база Neon), тому з цього списку прибраний.
    excludes=["tkinter", "pytest", "PySide6.QtWebEngineCore",
              "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick",
              "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=exe_name(),  # ToolSpec_v1.0.exe
    debug=False,
    strip=False,
    upx=False,  # UPX часто дає хибні спрацювання антивірусів
    console=False,
    version=_version_info,  # номер з toolspec/version.py
    icon="resources/toolspec.ico",  # іконка самого файлу exe в Провіднику
)
