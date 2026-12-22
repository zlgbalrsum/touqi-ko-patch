@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"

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
%PY_CMD% -B "%~dp0mod_gui.py" %*
if errorlevel 1 (
    echo [안내] 실행이 오류로 종료되었어요. 위 메시지를 확인해 주세요.
    pause
)
endlocal
