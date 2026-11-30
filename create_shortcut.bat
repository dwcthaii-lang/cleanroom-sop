@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut($d + '\SOP Phong sach.lnk'); $s.TargetPath='%~dp0start.bat'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7; $s.IconLocation='%SystemRoot%\System32\shell32.dll,13'; $s.Description='Mo app SOP Phong sach'; $s.Save(); $u=$w.CreateShortcut($d + '\Cap nhat SOP Phong sach.lnk'); $u.TargetPath='%~dp0update.bat'; $u.WorkingDirectory='%~dp0'; $u.IconLocation='%SystemRoot%\System32\shell32.dll,238'; $u.Save()"
echo Da tao 2 bieu tuong tren Desktop: "SOP Phong sach" va "Cap nhat SOP Phong sach".
