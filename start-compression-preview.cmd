@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Project Python environment not found. Follow the Python setup in README.md.
    exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run compression_preview.py ^
    --server.address 127.0.0.1 --server.port 8503 --server.headless true
exit /b %errorlevel%
