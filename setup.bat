@echo off
echo ============================================
echo   Desktop Pet - Environment Setup
echo ============================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.10+
    echo Download: https://www.python.org/downloads/
    pause
    exit /b 1
)
echo [OK] Python found:
python --version

:: Upgrade pip
echo.
echo [1/4] Upgrading pip...
python -m pip install --upgrade pip -q
echo [OK] pip is up to date

:: Core libs
echo.
echo [2/4] Installing core libs (Pillow)...
python -m pip install Pillow -q
echo [OK] Pillow installed

:: Windows libs
echo.
echo [3/4] Installing Windows libs (pywin32)...
python -m pip install pywin32 -q
echo [OK] pywin32 installed

:: AI + Tools
echo.
echo [4/4] Installing AI + tools (openai + PyInstaller)...
python -m pip install openai pyinstaller -q
echo [OK] openai + PyInstaller installed

echo.
echo ============================================
echo   Done! Fill in ZHIPU_API_KEY in main.py
echo   then run: python main.py
echo ============================================
echo.
pause
