@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Project Python environment not found. Follow the Python setup in README.md.
    exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run stitch_preview.py ^
    --server.address 127.0.0.1 --server.port 8502 --server.headless true ^
    --theme.base dark --theme.primaryColor "#F59E0B" --theme.backgroundColor "#0E131C" ^
    --theme.secondaryBackgroundColor "#171C25" --theme.textColor "#DEE2EF"
exit /b %errorlevel%
