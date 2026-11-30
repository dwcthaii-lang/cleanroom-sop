@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Cap nhat SOP Phong sach ===
echo Dang tat app cu (neu dang chay)...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
rem data\ and .venv\ are not tracked by git, so this never touches your videos, cache or settings
git fetch origin
git reset --hard origin/main
.venv\Scripts\python -m pip install -q -r requirements.txt
echo Xong. Dang mo app...
start "SOP Phong sach" /min cmd /c "%~dp0start.bat"
timeout /t 3 >nul
