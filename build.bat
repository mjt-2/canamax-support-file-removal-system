@echo off
REM ============================================================
REM  Builds "Trailer Row Remover.exe" - run this ONCE on Windows.
REM  Needs Python installed (python.org, tick "Add to PATH").
REM  The finished program ends up in the "dist" folder.
REM ============================================================
cd /d "%~dp0"
echo Installing what the build needs...
py -m pip install --upgrade pymupdf pyinstaller
if errorlevel 1 goto :fail

echo Building the program...
py -m PyInstaller --noconfirm --onefile --windowed --name "Trailer Row Remover" trailer_remover.py
if errorlevel 1 goto :fail

echo.
echo DONE. Your program is here:
echo   %~dp0dist\Trailer Row Remover.exe
echo Copy that one file to each analyst's computer (Desktop is easiest).
pause
exit /b 0

:fail
echo.
echo Build failed - scroll up to see the error.
pause
exit /b 1
