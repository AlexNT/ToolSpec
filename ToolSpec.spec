# Опис збірки ToolSpec.exe для PyInstaller. Запускати через build.ps1 або
# `python -m PyInstaller --noconfirm --clean ToolSpec.spec`.
#
# Режим onefile: один файл dist\ToolSpec.exe, який зручно копіювати. При
# старті він розпаковується в тимчасову папку (кілька секунд), але дані
# програма тримає поруч з exe (див. app_dir у main.py).
# console=False: без чорного вікна консолі позаду інтерфейсу.

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    # Іконка всередині exe для вікон програми (toolspec/ui/resources.py).
    datas=[("resources/toolspec.ico", "resources")],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    # Модулі, які програма не використовує: без них exe помітно менший.
    # psycopg не потрібен для SQLite; для PostgreSQL його треба прибрати звідси
    # і встановити перед збіркою.
    excludes=["tkinter", "pytest", "psycopg", "PySide6.QtWebEngineCore",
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
