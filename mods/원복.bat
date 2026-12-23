@echo off
chcp 65001 > nul
setlocal
set "PYTHONUTF8=1"
title 두칠 되돌리기
cd /d "%~dp0"
if not exist "%~dp0mod_manager.py" goto :not_unzipped

echo.
echo   무엇으로 되돌릴까요? 세이브는 어느 쪽이든 그대로예요.
echo.
echo   [1] 모드만 빼기        한국어 패치와 게임 안 [모드 설정] 화면은 남아요
echo   [2] 원작으로 되돌리기  한국어 패치까지 전부 빼고 중국어 원작이 돼요
echo   [3] 그만두기
echo.
set "CHOICE="
set "TARGET="
set /p "CHOICE=번호를 입력해 주세요 (1/2/3): "
if not defined CHOICE goto :invalid
set "CHOICE=%CHOICE:"=%"
if not defined CHOICE goto :invalid
set "CHOICE=%CHOICE: =%"
if not defined CHOICE goto :invalid

if "%CHOICE%"=="1" set "TARGET=ko"
if "%CHOICE%"=="2" set "TARGET=original"
if "%CHOICE%"=="3" goto :cancel
if not defined TARGET goto :invalid

call "%~dp0assets\find-python.cmd" parts
if defined PY_CMD goto :have_python
pause
exit /b 1

:have_python
set "RC=0"
if "%TARGET%"=="original" goto :restore
rem 한국어 패치를 다시 구우려면 부품이 필요해요. 못 받았으면 게임을 건드리기 전에 멈춰요
%PY_CMD% -B "%~dp0mod_manager.py" packages
if errorlevel 1 goto :no_packages
:restore
%PY_CMD% -B "%~dp0mod_manager.py" restore --target %TARGET% %*
if errorlevel 1 set "RC=1"
if "%RC%"=="1" echo [안내] 되돌리지 못했어요. 위에 나온 글을 확인해 주세요.
echo.
pause
endlocal & exit /b %RC%

:no_packages
echo [안내] 부품이 없어서 아무것도 바꾸지 않았어요. 원작으로 돌아가는 [2] 번은 부품 없이도 돼요.
pause
exit /b 1

:invalid
echo [안내] 1 · 2 · 3 가운데 하나가 아니라서 그만뒀어요. 게임은 그대로예요.
pause
exit /b 0

:cancel
echo [안내] 그만뒀어요. 게임은 그대로예요.
pause
exit /b 0

:not_unzipped
echo [오류] 이 파일과 함께 있어야 할 모드 파일을 찾지 못했어요.
echo   - ZIP 안에서 바로 열었다면: 압축을 한 폴더에 모두 푼 뒤, 그 폴더에서 다시 열어 주세요.
echo   - updates 폴더를 지웠다면: install.bat 을 다시 눌러 주세요. 지운 파일을 다시 받아요.
pause
exit /b 1
