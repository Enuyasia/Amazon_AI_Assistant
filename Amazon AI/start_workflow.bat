@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo  ========================================
echo   启动亚马逊调研工作流 - LangGraph
echo  ========================================
echo.
echo  正在启动服务...
echo  访问地址: http://localhost:8000
echo  按 Ctrl+C 停止服务
echo.
.venv\Scripts\python.exe -m amazon_workflow.main
pause
