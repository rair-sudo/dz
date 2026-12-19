@echo off
setlocal
call "%~dp0scripts\test.bat"
exit /b %errorlevel%
