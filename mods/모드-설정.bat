@echo off
chcp 65001 > nul
setlocal
set "PYTHONUTF8=1"
title 두칠 모드 설정
cd /d "%~dp0"
if not exist "%~dp0mod_gui.py" goto :not_unzipped

echo.
echo   두칠 모드 설정을 여는 중이에요. 곧 브라우저에 창이 떠요.
echo   이 까만 창은 모드 창이 도는 동안 켜 두세요. 다 쓰면 모드 창의 「닫기」를 누르거나 이 창을 닫으면 돼요.
echo.

call "%~dp0assets\find-python.cmd" parts
if defined PY_CMD goto :have_python
pause
exit /b 1

:have_python
%PY_CMD% -B "%~dp0mod_manager.py" packages
%PY_CMD% -B "%~dp0mod_gui.py" %*
if errorlevel 1 (
    echo [안내] 도중에 문제가 생겨 멈췄어요. 위에 나온 글을 확인해 주세요.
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
