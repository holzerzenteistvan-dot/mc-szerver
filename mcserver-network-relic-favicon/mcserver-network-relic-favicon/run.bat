@echo off
setlocal
cd /d "%~dp0"

if not exist .env (
  copy .env.example .env >nul
  echo Letrehoztam a .env fajlt. Toltsd ki a Discord-, Groq- es adminadatokat, majd inditsd ujra a run.bat fajlt.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 (
    echo Nem sikerult a Python virtualis kornyezet letrehozasa.
    pause
    exit /b 1
  )
)

set "PYTHON_BIN=%~dp0.venv\Scripts\python.exe"
"%PYTHON_BIN%" -c "import fastapi, discord, groq, dotenv, uvicorn" >nul 2>nul
if errorlevel 1 (
  "%PYTHON_BIN%" -m pip install --upgrade pip
  "%PYTHON_BIN%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo A fuggosegek telepitese nem sikerult.
    pause
    exit /b 1
  )
)

for /f "delims=" %%i in ('"%PYTHON_BIN%" -c "from dotenv import dotenv_values; print(dotenv_values('.env').get('WEB_HOST') or '0.0.0.0')"') do set "WEB_HOST=%%i"
for /f "delims=" %%i in ('"%PYTHON_BIN%" -c "from dotenv import dotenv_values; print(dotenv_values('.env').get('WEB_PORT') or '8000')"') do set "WEB_PORT=%%i"

start "MCSERVER NETWORK weboldal" /D "%~dp0" cmd /k ""%PYTHON_BIN%" -m uvicorn web.app:app --host %WEB_HOST% --port %WEB_PORT%"
start "MCSERVER NETWORK Discord bot" /D "%~dp0" cmd /k "for /L %%i in (1,1,999999) do ("%PYTHON_BIN%" -m bot.main & timeout /t 10 /nobreak >nul)"

echo A weboldal es a Discord bot kulon ablakban elindult.
echo Weboldal: http://127.0.0.1:%WEB_PORT%
endlocal
