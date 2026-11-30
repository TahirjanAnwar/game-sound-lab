@echo off
rem Optional: the Local engine for Game Sound Lab - Stable Audio Open on your NVIDIA GPU, free per sound.
rem Needs about 3 GB of Python packages, a 5 GB model, a free Hugging Face account and 6+ GB of GPU memory.
cd /d "%~dp0"
if not exist ".venv-local\Scripts\python.exe" (
  py -3.12 -m venv .venv-local
  if errorlevel 1 (
    echo Python 3.12 is needed: https://www.python.org/downloads/
    pause
    exit /b 1
  )
)
".venv-local\Scripts\python.exe" -m pip install --upgrade pip
".venv-local\Scripts\python.exe" -m pip install -r requirements-local.txt
if errorlevel 1 (
  echo Installing the packages failed - see the messages above.
  pause
  exit /b 1
)
echo.
if exist "models\stable-audio-open-1.0\transformer\diffusion_pytorch_model.safetensors" (
  echo The model is already in models\stable-audio-open-1.0 - no Hugging Face login needed.
) else (
  echo Stable Audio Open is free, but you accept its licence once:
  echo   1. Make a free account at https://huggingface.co if you don't have one.
  echo   2. Open https://huggingface.co/stabilityai/stable-audio-open-1.0 and press "Agree and access repository".
  echo   3. Make a Read token at https://huggingface.co/settings/tokens and paste it below.
  echo   No token? Download the model files in your browser into models\stable-audio-open-1.0 - see the README.
  echo.
  if exist ".venv-local\Scripts\hf.exe" (
    ".venv-local\Scripts\hf.exe" auth login
  ) else (
    ".venv-local\Scripts\huggingface-cli.exe" login
  )
  ".venv-local\Scripts\python.exe" local_engine.py --download
)
".venv-local\Scripts\python.exe" local_engine.py --check
echo.
echo Done. In Game Sound Lab, choose "Local" under "How to make sounds".
pause
