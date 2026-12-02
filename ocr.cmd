@echo off
setlocal
set "OCR_PY=python"
if exist "%~dp0.venv\Scripts\python.exe" set "OCR_PY=%~dp0.venv\Scripts\python.exe"
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
if /I "%~1"=="serve" (
    "%OCR_PY%" -X utf8 -m dococr.api
) else (
    "%OCR_PY%" -X utf8 -m dococr %*
)
exit /b %errorlevel%
