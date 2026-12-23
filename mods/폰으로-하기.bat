@echo off
chcp 65001 > nul
if not exist "%~dp0assets\phone\guide.html" goto :not_unzipped
start "" "%~dp0assets\phone\guide.html"
exit /b 0

:not_unzipped
echo [오류] 이 파일과 함께 있어야 할 안내 파일을 찾지 못했어요.
echo   - ZIP 안에서 바로 열었다면: 압축을 한 폴더에 모두 푼 뒤, 그 폴더에서 다시 열어 주세요.
echo   - updates 폴더를 지웠다면: install.bat 을 다시 눌러 주세요. 지운 파일을 다시 받아요.
pause
exit /b 1
