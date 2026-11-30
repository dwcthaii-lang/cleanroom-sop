@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Chua cai dat. Chay setup.bat truoc.
  pause
  exit /b 1
)
title SOP Phong sach (dong cua so nay = tat app)
.venv\Scripts\python run.py
if errorlevel 1 pause
