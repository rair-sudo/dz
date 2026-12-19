@echo off
setlocal
set "errorlevel="
set "PYTHONIOENCODING=utf-8"
pushd "%~dp0" || exit /b 1
if exist scripts\python-path.bat call scripts\python-path.bat
python -X utf8 -m src.main %*
set "exit_code=%errorlevel%"
popd
exit /b %exit_code%
