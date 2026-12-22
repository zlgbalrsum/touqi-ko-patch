@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"

echo ========================================================
echo   《두칠(頭七)》 모드 복구 도구
echo ========================================================
echo   [1] 순정 한국어 패치로 복구 (모드/스킨/리본만 제거)
echo   [2] 중국어 원작으로 완전 복구 (한패 포함 전부 원복)
echo   [3] 취소
echo ========================================================
set "CHOICE="
set "TARGET="
set /p "CHOICE=원하시는 번호를 입력해 주세요 (1/2/3): "
if not defined CHOICE goto :invalid
set "CHOICE=%CHOICE:"=%"
if not defined CHOICE goto :invalid
set "CHOICE=%CHOICE: =%"
if not defined CHOICE goto :invalid

if "%CHOICE%"=="1" set "TARGET=ko"
if "%CHOICE%"=="2" set "TARGET=original"
if "%CHOICE%"=="3" goto :cancel
if not defined TARGET goto :invalid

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
%PY_CMD% -B "%~dp0mod_manager.py" restore --target %TARGET%
if errorlevel 1 echo [안내] 복구가 오류로 끝났어요. 위 메시지를 확인해 주세요.
echo.
pause
endlocal
exit /b 0

:invalid
echo [안내] 올바른 번호를 입력하지 않아 취소했어요.
pause
exit /b 0

:cancel
echo [안내] 복구를 취소했어요.
pause
exit /b 0
