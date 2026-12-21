@echo off
setlocal
cd /d "%~dp0"
python "%~dp0noy_signin.py" %*
set EXITCODE=%ERRORLEVEL%
echo %cmdcmdline% | find /i "%~nx0" >nul
if not errorlevel 1 pause
exit /b %EXITCODE%
