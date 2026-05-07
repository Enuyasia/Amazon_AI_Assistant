@echo off
chcp 65001 >nul
echo.
echo  ========================================
echo   LangGraph Visualizer 启动中...
echo  ========================================
echo.
echo  访问地址: http://localhost:5679
echo  按 Ctrl+C 停止服务
echo.
cd /d "%~dp0"
.venv\Scripts\python.exe visualizer\server.py
pause
