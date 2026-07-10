@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "venv\Scripts\activate.bat" (
    echo 가상환경이 없습니다. python -m venv venv 실행 후 requirements.txt를 설치해 주세요.
    pause
    exit /b 1
)

call venv\Scripts\activate
streamlit run app.py
