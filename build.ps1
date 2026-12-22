# Повна збірка ToolSpec: перевірка синтаксису, тести, exe.
# Запуск з кореня проєкту: powershell -ExecutionPolicy Bypass -File build.ps1
# Якщо тести впали, exe не збирається: битий код не має потрапити в dist.
# Результат: dist\ToolSpec_v<версія>.exe, номер з toolspec\version.py.
# Файли попередніх версій у dist\ лишаються. Проміжні файли PyInstaller лежать у build\.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Файли входу Google не лежать у git, на кожному ПК їх треба покласти в
# resources\ руками. Без них exe не запуститься ніде, тому зупиняємось одразу,
# ще до тестів. Усередині exe вони потім читаються з розпакованої папки.
foreach ($name in "google_client.json", "organization.json") {
    if (-not (Test-Path "resources\$name" -PathType Leaf)) {
        throw "Немає resources\$name (налаштування входу Google). Скопіюйте його з ПК, де збірка працює."
    }
}

# Назву файлу дає той самий модуль, що й для ToolSpec.spec, щоб вони не розійшлись.
$exeName = python -c "from toolspec.version import exe_name; print(exe_name())"
if ($LASTEXITCODE -ne 0 -or -not $exeName) { throw "Не вдалося прочитати версію з toolspec\version.py" }

python -m compileall -q main.py toolspec tests
if ($LASTEXITCODE -ne 0) { throw "Помилка компіляції" }

python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Тести не пройшли, exe не зібрано" }

python -m PyInstaller --noconfirm --clean --log-level WARN ToolSpec.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller завершився з помилкою" }

# Контроль готового exe: файли входу мають бути всередині, а не поруч.
python tools\check_exe_resources.py "dist\$exeName"
if ($LASTEXITCODE -ne 0) { throw "У зібраному exe немає файлів входу Google" }

Write-Host "Готово: $PSScriptRoot\dist\$exeName"
