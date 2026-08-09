@echo off
title EasyFilter
chcp 65001 >nul

echo.
echo ========================================
echo  EasyFilter - PoE Filter CN Tool
echo ========================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.11+.
    echo         https://www.python.org/downloads/
    pause
    exit /b 1
)

python -c "import PyQt6" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing dependency PyQt6 ...
    python -m pip install PyQt6 -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [ERROR] Failed to install PyQt6. Run manually:
        echo   pip install PyQt6 -i https://pypi.tuna.tsinghua.edu.cn/simple
        pause
        exit /b 1
    )
)

echo [INFO] Starting EasyFilter ...
echo.

python main.py

echo.
echo Program exited.
pause
