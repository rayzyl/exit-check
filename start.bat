@echo off
chcp 65001 >nul
title EXIT CHECK
cd /d "%~dp0"

rem 优先使用打包好的 EXE
if exist "%~dp0ExitCheck.exe" (
  start "" "%~dp0ExitCheck.exe"
  exit /b 0
)

rem 源码方式运行
set "PY="
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY (
  for /f "delims=" %%i in ('where python 2^>nul') do if not defined PY set "PY=%%i"
)
if not defined PY (
  echo [ERR] 找不到 Python 3，请先安装 Python 3.10+ 或下载 EXE 版本
  pause
  exit /b 1
)
set "PYTHONIOENCODING=utf-8"
"%PY%" "%~dp0app.py" --open
pause
