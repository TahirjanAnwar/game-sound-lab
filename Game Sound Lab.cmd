@echo off
rem Starts the Game Sound Lab app (opens its own window). Keep this console open while you use it.
title Game Sound Lab - keep this window open while using the app (close it to quit)
cd /d "%~dp0"
".venv\Scripts\python.exe" app.py %*
if errorlevel 1 (
  echo.
  echo Game Sound Lab stopped with an error - see the messages above.
  pause
)
