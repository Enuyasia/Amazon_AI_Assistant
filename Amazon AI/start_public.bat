@echo off
cd /d "%~dp0"

echo.
echo  ========================================
echo   Amazon Workflow - Public Mode
echo  ========================================
echo.
echo  Local:  http://localhost:8000
echo  Public: https://ai.hanyudollen.com
echo.

where cloudflared >nul 2>nul
if errorlevel 1 (
    echo  [ERROR] cloudflared not found in PATH.
    echo  Download: https://github.com/cloudflare/cloudflared/releases/latest
    pause
    exit /b 1
)

if not exist "%USERPROFILE%\.cloudflared\config.yml" (
    echo  [ERROR] config.yml not found at %USERPROFILE%\.cloudflared\
    pause
    exit /b 1
)

start "Amazon Workflow" cmd /k ".venv\Scripts\python.exe -m amazon_workflow.main"

timeout /t 3 /nobreak >nul

start "Cloudflare Tunnel" cmd /k "cloudflared tunnel run amazon-ai"

echo.
echo  Two windows launched. Open https://ai.hanyudollen.com in ~5s.
echo.
pause
