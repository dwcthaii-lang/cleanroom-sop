@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Cai dat SOP Phong sach ===
where ffmpeg >nul 2>nul || (
  echo [!] Chua co ffmpeg. Dang cai bang winget...
  winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
  echo [!] Cai xong ffmpeg: hay DONG cua so nay, mo lai roi chay setup.bat lan nua.
  pause
  exit /b
)
if not exist .venv (
  py -3.12 -m venv .venv 2>nul || python -m venv .venv
)
if not exist .venv\Scripts\python.exe (
  echo [LOI] Khong tao duoc moi truong Python. Cai Python 3.12: winget install -e --id Python.Python.3.12
  pause
  exit /b 1
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\check_env.py
call "%~dp0create_shortcut.bat"
echo.
echo Xong. Bam dup bieu tuong "SOP Phong sach" tren Desktop de mo ung dung.
pause
