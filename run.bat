@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt
python music_player.py
pause
