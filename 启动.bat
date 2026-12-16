@echo off
chcp 65001 >nul
cd /d "%~dp0"
title KK Player

where python >nul 2>nul
if errorlevel 1 (
    echo 未检测到 Python，请先安装 Python 3.10+ 并加入 PATH。
    pause
    exit /b 1
)

python src\main.py %*
if errorlevel 1 (
    echo.
    echo 启动失败，请查看上方报错。
    pause
)
