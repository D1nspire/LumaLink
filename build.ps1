$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath=if($env:LUMALINK_PYTHON){$env:LUMALINK_PYTHON}elseif(Test-Path -LiteralPath '.venv\Scripts\python.exe'){Join-Path $PSScriptRoot '.venv\Scripts\python.exe'}else{(Get-Command python -ErrorAction Stop).Source}
& $pythonPath -m PyInstaller --noconfirm --clean --onefile --windowed --name LumaLink --icon web\assets\lumalink.ico --distpath outputs\release --workpath build --add-data 'web;web' --collect-data webview --hidden-import webview.platforms.edgechromium --hidden-import pystray._win32 --collect-submodules bleak --collect-submodules winrt --exclude-module PyQt5 --exclude-module PySide6 --exclude-module matplotlib lumalink.py
if($LASTEXITCODE -ne 0){throw 'Build failed'}
Copy-Item -LiteralPath 'LICENSE' -Destination 'outputs\release\LICENSE' -Force
Copy-Item -LiteralPath 'README.md' -Destination 'outputs\release\README.md' -Force
