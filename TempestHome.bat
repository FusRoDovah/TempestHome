@echo off
rem Starts TempestHome from source. The first start installs the dependencies.
cd /d "%~dp0"
if not exist ".venv\.ready4" (
    echo Installing dependencies, this takes a moment...
    if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv || goto failed
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
    if exist "..\TempestThemes\pyproject.toml" (
        rem Working on both: use the TempestThemes checkout next to this folder instead of the pinned release
        ".venv\Scripts\python.exe" -m pip install -e ..\TempestThemes || goto failed
    )
    echo ok> ".venv\.ready4"
)
start "" ".venv\Scripts\pythonw.exe" -m tempesthome
exit /b 0

:failed
echo.
echo Setup failed. The messages above show the reason.
echo Python 3.12 or newer is required: https://www.python.org/downloads/
pause
exit /b 1
