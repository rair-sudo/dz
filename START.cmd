@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist "output\" mkdir "output" || goto failed
for %%i in (server sensors store) do (
    echo ===== %%i.yaml =====
    call run.bat < "examples\%%i.conf" > "output\%%i.yaml"
    if errorlevel 1 goto failed
    type "output\%%i.yaml"
)
echo Saved in "%CD%\output"
popd
pause
exit /b 0

:failed
echo Could not run the examples. Check Python 3.10+ and the project files. 1>&2
popd
pause
exit /b 1
