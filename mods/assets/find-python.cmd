@echo off
rem Puts a working Python into PY_CMD. Usage: call find-python.cmd [parts]
rem Order: (parts only) an installed Python that already has the parts, the bundled one, any installed one.
set "PY_CMD="
set "PY_HOME=%~dp0..\..\python"
set "PY_CHECK=import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 10) else 1)"
set "PY_PARTS=import sys; from importlib.util import find_spec as f; raise SystemExit(0 if sys.version_info[:2] >= (3, 10) and all(map(f, ('PIL', 'numpy', 'cv2', 'fontTools'))) else 1)"
if not "%~1"=="parts" goto :bundled
python -c "%PY_PARTS%" >nul 2>&1 && set "PY_CMD=python"
if defined PY_CMD exit /b 0
py -3 -c "%PY_PARTS%" >nul 2>&1 && set "PY_CMD=py -3"
if defined PY_CMD exit /b 0
:bundled
if not exist "%PY_HOME%\python.exe" goto :installed
"%PY_HOME%\python.exe" -s -c "import ssl" >nul 2>&1 && set PY_CMD="%PY_HOME%\python.exe" -s -X utf8
if defined PY_CMD exit /b 0
:installed
python -c "%PY_CHECK%" >nul 2>&1 && set "PY_CMD=python"
if defined PY_CMD exit /b 0
py -3 -c "%PY_CHECK%" >nul 2>&1 && set "PY_CMD=py -3"
if defined PY_CMD exit /b 0
echo [ERROR] Python is missing. / ZIP 에 함께 든 파이썬(python 폴더)을 열지 못했어요.
echo   ZIP 을 새 폴더에 모두 다시 풀어 주세요. 그래도 안 되면 python.org 에서 Python 3.10 이상을 깔아 주세요.
exit /b 1
