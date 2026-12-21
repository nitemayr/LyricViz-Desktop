@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo First run: setting up LyricViz. This takes a minute...
  py -3 -m venv .venv 2>nul || python -m venv .venv
  if not exist ".venv\Scripts\python.exe" (
    echo Python 3.10+ is needed. Get it from https://www.python.org/downloads/ and tick "Add to PATH".
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
)
rem (re)install components whenever requirements.txt changes (first run, or after an update)
fc /b requirements.txt ".venv\req.stamp" >nul 2>&1 || (
  echo Installing LyricViz components...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (pause & exit /b 1)
  copy /y requirements.txt ".venv\req.stamp" >nul
)
start "" ".venv\Scripts\pythonw.exe" -m lyricviz_app %*
