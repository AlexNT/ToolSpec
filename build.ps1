# Повна збірка ToolSpec: перевірка синтаксису, тести, exe.
# Запуск з кореня проєкту: powershell -ExecutionPolicy Bypass -File build.ps1
# Якщо тести впали, exe не збирається: битий код не має потрапити в dist.
# Результат: dist\ToolSpec.exe. Проміжні файли PyInstaller лежать у build\.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m compileall -q main.py toolspec tests
if ($LASTEXITCODE -ne 0) { throw "Помилка компіляції" }

python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Тести не пройшли, exe не зібрано" }

python -m PyInstaller --noconfirm --clean --log-level WARN ToolSpec.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller завершився з помилкою" }

Write-Host "Готово: $PSScriptRoot\dist\ToolSpec.exe"
