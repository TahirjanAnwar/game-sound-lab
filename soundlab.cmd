@echo off
rem Game Sound Lab from the command line, for example:  soundlab.cmd status my-game
rem Run "soundlab.cmd --help" to see every command.
"%~dp0.venv\Scripts\python.exe" "%~dp0soundlab.py" %*
