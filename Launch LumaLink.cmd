@echo off
if exist "%~dp0outputs\release\LumaLink.exe" (
  start "" "%~dp0outputs\release\LumaLink.exe"
) else (
  if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0lumalink.py"
  ) else (
    python "%~dp0lumalink.py"
  )
)
