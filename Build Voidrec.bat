@echo off
rem Double-click to build dist\voidrec.exe from the code as it is now, and start it.
cd /d "%~dp0"

:check
tasklist /fi "imagename eq voidrec.exe" 2>nul | "%SystemRoot%\System32\find.exe" /i "voidrec.exe" >nul
if not errorlevel 1 (
  echo Voidrec is running, so its exe cannot be replaced.
  echo Right-click its icon in the taskbar corner, choose "Quit Voidrec", then press a key here.
  pause >nul
  goto check
)

py build.py
if errorlevel 1 (
  echo.
  echo The build failed - see above.
  pause
  exit /b 1
)

start "" "%~dp0dist\voidrec.exe"
