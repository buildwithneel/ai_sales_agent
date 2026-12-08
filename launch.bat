@echo off
setlocal enabledelayedexpansion

title Vidur AI Sales OS - Unified Launcher
cd /d "%~dp0"

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "BACKEND_DIR=%ROOT_DIR%\backend"
set "DRY_RUN=0"
if /i "%~1"=="--check" set "DRY_RUN=1"

echo ========================================================================
echo                  VIDUR AI SALES OS - UNIFIED LAUNCHER
echo ========================================================================
echo.

:: 1. Verify Node.js
echo [1/6] Checking Node.js...
where node >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Node.js is not installed or missing from PATH.
    echo         Download from: https://nodejs.org/
    if "%DRY_RUN%"=="0" pause
    exit /b 1
)
for /f "tokens=*" %%v in ('node -v') do set "NODE_VER=%%v"
echo       Detected Node.js: %NODE_VER%

:: 2. Verify Python (prefer local backend venv if present)
echo [2/6] Checking Python runtime...
set "PYTHON_BIN=python"
if exist "%BACKEND_DIR%\venv\Scripts\python.exe" (
    set "PYTHON_BIN=%BACKEND_DIR%\venv\Scripts\python.exe"
) else if exist "%BACKEND_DIR%\.venv\Scripts\python.exe" (
    set "PYTHON_BIN=%BACKEND_DIR%\.venv\Scripts\python.exe"
) else (
    where python >nul 2>nul
    if %errorlevel% neq 0 (
        echo [ERROR] Python 3.10+ is not installed or missing from PATH.
        if "%DRY_RUN%"=="0" pause
        exit /b 1
    )
)
for /f "tokens=*" %%p in ('"%PYTHON_BIN%" --version 2^>^&1') do set "PY_VER=%%p"
echo       Using Python: %PY_VER%

:: 3. Install frontend dependencies if missing
echo [3/6] Checking frontend dependencies...
if not exist "%ROOT_DIR%\node_modules\" (
    echo       Installing npm packages...
    call npm.cmd install
    if %errorlevel% neq 0 (
        echo [ERROR] npm install failed.
        if "%DRY_RUN%"=="0" pause
        exit /b %errorlevel%
    )
) else (
    echo       node_modules ready.
)

:: 4. Check backend core packages
echo [4/6] Checking backend dependencies...
"%PYTHON_BIN%" -c "import fastapi, uvicorn, sqlalchemy, alembic" >nul 2>nul
if %errorlevel% neq 0 (
    echo       Installing backend dependencies from backend\requirements-api.txt...
    "%PYTHON_BIN%" -m pip install -r "%BACKEND_DIR%\requirements-api.txt"
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to install backend Python dependencies.
        if "%DRY_RUN%"=="0" pause
        exit /b %errorlevel%
    )
) else (
    echo       Backend Python packages ready.
)

:: 5. Run Alembic migrations
echo [5/6] Applying database migrations...
pushd "%BACKEND_DIR%"
"%PYTHON_BIN%" -m alembic upgrade head
if %errorlevel% neq 0 (
    echo [WARN] Alembic upgrade returned code %errorlevel%; api_server startup will verify schema.
)
popd

if "%DRY_RUN%"=="1" (
    echo.
    echo [CHECK PASSED] Preflight checks succeeded. Exiting without starting servers.
    exit /b 0
)

:: 6. Clear stale listeners on ports 8000/3000 and start Backend + Frontend
echo [6/6] Preparing ports 8000 and 3000...
call :free_port 8000
call :free_port 3000
timeout /t 1 /nobreak >nul

echo       Starting FastAPI Backend (:8000) in dedicated window...
start "Vidur Backend (FastAPI - :8000)" /D "%BACKEND_DIR%" cmd /k "%PYTHON_BIN%" api_server.py

echo       Waiting for Backend /health...
set /a WAIT_TRIES=0
:wait_backend
set /a WAIT_TRIES+=1
"%PYTHON_BIN%" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=1)" >nul 2>nul
if %errorlevel%==0 (
    echo       Backend is healthy on http://localhost:8000
    goto backend_ready
)
if %WAIT_TRIES% geq 15 (
    echo [WARN] Backend did not respond to /health within 15s; continuing frontend launch...
    goto backend_ready
)
timeout /t 1 /nobreak >nul
goto wait_backend

:backend_ready
echo.
echo ========================================================================
echo   Backend API:   http://localhost:8000
echo   API Docs:      http://localhost:8000/docs
echo   Frontend UI:   http://localhost:3000
echo   Keep this window and the Backend window open while using Vidur.
echo ========================================================================
echo.

:: Open browser slightly delayed after Vite begins binding port 3000
start "" /b powershell -NoProfile -Command "Start-Sleep -Seconds 2; Start-Process 'http://localhost:3000'"

echo       Starting Frontend Vite Dev Server (:3000) in this window...
call npm.cmd run dev

echo.
echo [INFO] Frontend dev server exited with code %errorlevel%.
pause
exit /b %errorlevel%

:free_port
powershell -NoProfile -Command "$pids = Get-NetTCPConnection -LocalPort %~1 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique; foreach ($pidItem in $pids) { if ($pidItem -gt 0) { Write-Host ('      Stopping existing process PID ' + $pidItem + ' on port %~1...'); Stop-Process -Id $pidItem -Force -ErrorAction SilentlyContinue } }"
exit /b 0
