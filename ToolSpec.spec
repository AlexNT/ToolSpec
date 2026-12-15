# Опис збірки ToolSpec.exe для PyInstaller. Запускати через build.ps1 або
# `python -m PyInstaller --noconfirm --clean ToolSpec.spec`.
#
# Режим onefile: один файл dist\ToolSpec.exe, який зручно копіювати. При
# старті він розпаковується в тимчасову папку (кілька секунд), але дані
# програма тримає в окремій папці даних користувача (див. toolspec/paths.py).
# console=False: без чорного вікна консолі позаду інтерфейсу.

from pathlib import Path

# Файли входу Google (не в git, див. .gitignore). Без них exe збереться,
# але при старті скаже, що налаштувань входу немає.
_google_files = [(f"resources/{name}", "resources")
                 for name in ("google_client.json", "organization.json")
                 if Path("resources", name).is_file()]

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
    name="ToolSpec",
    debug=False,
    strip=False,
    upx=False,  # UPX часто дає хибні спрацювання антивірусів
    console=False,
    icon="resources/toolspec.ico",  # іконка самого файлу exe в Провіднику
)
