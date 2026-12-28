@echo off
chcp 65001 >nul
cd /d "%~dp0"

python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 goto no_python

python -c "import pygame" >nul 2>nul
if not errorlevel 1 goto play

echo 게임 화면을 그리는 데 필요한 pygame-ce를 설치합니다.
echo 계속하려면 아무 키나 누르고, 그만두려면 이 창을 닫으세요.
pause >nul
python -m pip install -r requirements.txt
if errorlevel 1 goto failed

:play
start "" pythonw play_gui.py
exit /b

:no_python
echo Python 3.10 이상을 찾지 못했습니다.
echo https://www.python.org/downloads/ 에서 설치해 주세요.
echo 설치 첫 화면에서 "Add python.exe to PATH"를 꼭 체크해야 합니다.
echo.
pause
exit /b 1

:failed
echo.
echo 설치하지 못했습니다. 인터넷 연결을 확인하고 다시 실행해 주세요.
pause
exit /b 1
