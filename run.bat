@echo off
setlocal
set "errorlevel="
set "PYTHONIOENCODING=utf-8"
pushd "%~dp0" || exit /b 1
python -X utf8 -m src.main %*
set "exit_code=%errorlevel%"
popd
exit /b %exit_code%
