@echo off
setlocal
if defined SWAT3_PYTHON goto use_override

py -3 -c "import sys; sys.exit(sys.version_info < (3, 12) or sys.maxsize <= 2**32)" >nul 2>&1
if not errorlevel 1 goto use_launcher
python -c "import sys; sys.exit(sys.version_info < (3, 12) or sys.maxsize <= 2**32)" >nul 2>&1
if not errorlevel 1 goto use_python
set "local_python=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%local_python%" goto use_local

where winget >nul 2>&1
if errorlevel 1 (
    echo Windows App Installer ^(winget^) or native Python 3.12+ is required. 1>&2
    exit /b 1
)
winget install --exact --id Python.Python.3.12 --source winget --scope user
if errorlevel 1 exit /b %errorlevel%
if exist "%local_python%" goto use_local
echo Python setup did not create "%local_python%". 1>&2
exit /b 1

:use_override
"%SWAT3_PYTHON%" "%~dp0play.py" %*
exit /b %errorlevel%

:use_launcher
py -3 "%~dp0play.py" %*
exit /b %errorlevel%

:use_python
python "%~dp0play.py" %*
exit /b %errorlevel%

:use_local
"%local_python%" "%~dp0play.py" %*
exit /b %errorlevel%
