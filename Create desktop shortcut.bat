@echo off
rem Creates a "LyricViz" shortcut on your desktop with the LyricViz icon.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Run LyricViz.bat once first, so LyricViz is set up.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'LyricViz.lnk')); $s.TargetPath=(Resolve-Path '.venv\Scripts\pythonw.exe').Path; $s.Arguments='-m lyricviz_app'; $s.WorkingDirectory=(Get-Location).Path; $s.IconLocation=(Resolve-Path 'lyricviz_app\icons\lyricviz.ico').Path; $s.Description='LyricViz'; $s.Save()"
if errorlevel 1 (
  echo Could not create the shortcut.
) else (
  echo Done: LyricViz is on your desktop.
)
pause
