@echo off
cd /d "%~dp0"
set PY=python
where python >nul 2>nul || set PY=py

echo Installing packages...
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail

echo Building MyLoveforYOU.exe ...
%PY% -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --icon MyLoveforYOU.ico ^
  --add-data "MyLoveforYOU.ico;." --add-data "MyLoveforYOU.png;." ^
  --name MyLoveforYOU music_player.py
if errorlevel 1 goto fail

if not exist release mkdir release
copy /Y dist\MyLoveforYOU.exe release\ >nul
xcopy /E /I /Y music release\music >nul
echo.
echo DONE. Your app is in the "release" folder: MyLoveforYOU.exe
echo Put songs in release\music. Copy the whole release folder anywhere.
pause
exit /b 0

:fail
echo.
echo Build failed. Make sure Python is installed (tick "Add Python to PATH"), then run again.
pause
exit /b 1
