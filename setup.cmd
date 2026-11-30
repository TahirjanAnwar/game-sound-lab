@echo off
rem One-time setup after downloading Game Sound Lab from GitHub: creates .venv with Python 3.12,
rem installs the app, installs the game-sound-list skill for Claude Code and puts a shortcut on the
rem desktop. The optional Local engine (Stable Audio Open on your GPU) is separate: setup-local.cmd.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 (
    echo Python 3.12 is needed: https://www.python.org/downloads/
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Installing the packages failed - see the messages above.
  pause
  exit /b 1
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo.
  echo FFmpeg is needed to clean the sounds. Install it, then open a new window:
  echo     winget install Gyan.FFmpeg
)
if not exist "%USERPROFILE%\.claude\skills\game-sound-list" mkdir "%USERPROFILE%\.claude\skills\game-sound-list"
copy /y "skill\game-sound-list\SKILL.md" "%USERPROFILE%\.claude\skills\game-sound-list\SKILL.md" >nul
set "GSL_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=$env:GSL_DIR; $s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Game Sound Lab.lnk'); $s.TargetPath=$d+'Game Sound Lab.cmd'; $s.WorkingDirectory=$d; $s.WindowStyle=7; $s.IconLocation=$d+'assets\game_sound_lab.ico'; $s.Save()"
echo.
echo Setup finished. Start the app with the "Game Sound Lab" shortcut on the desktop.
pause
