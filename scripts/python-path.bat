@echo off
rem Called inside setlocal from the project root. Keep stdin for the translator.
if exist "runtime\python.exe" (
    set "PATH=%CD%\runtime;%PATH%"
    exit /b 0
)
rem Prefer an existing Python on PATH over a per-user installation.
for %%P in (python.exe) do set "dz_python=%%~$PATH:P"
if defined dz_python if /i not "%dz_python%"=="%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" exit /b 0
for %%V in (315 314 313 312 311 310) do (
    if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
        set "PATH=%LOCALAPPDATA%\Programs\Python\Python%%V;%PATH%"
        exit /b 0
    )
)
