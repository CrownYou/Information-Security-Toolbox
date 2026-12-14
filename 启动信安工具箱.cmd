@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Desktop shortcut icon: app\assets\快捷方式图标.ico
python main.py
if errorlevel 1 pause
