@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"
if not exist "%~dp0mod_gui.py" goto :not_unzipped

echo ========================================================
echo   《두칠(頭七)》 모드 설정 매니저를 시작할게요...
echo ========================================================

set "PY_CMD="
set "PY_CHECK=import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 10) else 1)"
python -c "%PY_CHECK%" > nul 2>&1
if not errorlevel 1 set "PY_CMD=python"
if defined PY_CMD goto :have_python
py -3 -c "%PY_CHECK%" > nul 2>&1
if not errorlevel 1 set "PY_CMD=py -3"
if defined PY_CMD goto :have_python
echo [오류] Python 3.10 이상을 찾지 못했어요. python.org 에서 설치할 때 "Add python.exe to PATH" 를 체크한 뒤 다시 실행해 주세요.
pause
exit /b 1

:have_python
%PY_CMD% -B "%~dp0mod_manager.py" packages
%PY_CMD% -B "%~dp0mod_gui.py" %*
if errorlevel 1 (
    echo [안내] 실행이 오류로 종료되었어요. 위 메시지를 확인해 주세요.
    pause
    exit /b 1
)
endlocal
exit /b 0

:not_unzipped
echo [오류] 이 파일과 함께 있어야 할 모드 파일을 찾지 못했어요.
echo   - ZIP 안에서 바로 열었다면: 압축을 한 폴더에 모두 푼 뒤, 그 폴더에서 다시 열어 주세요.
echo   - updates 폴더를 지웠다면: install.bat 을 다시 눌러 주세요. 지운 파일을 다시 받아요.
pause
exit /b 1
