@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Building EXIT CHECK ...
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean --onedir --noconsole --name ExitCheck --icon assets\icon.ico --add-data "index.html;." app.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
copy /y README.md "dist\ExitCheck\README.md" >nul
copy /y LICENSE "dist\ExitCheck\LICENSE" >nul
powershell -NoProfile -Command "Compress-Archive -Path 'dist\ExitCheck' -DestinationPath 'ExitCheck-win64.zip' -Force"
echo Done: dist\ExitCheck\ExitCheck.exe  /  ExitCheck-win64.zip
pause
