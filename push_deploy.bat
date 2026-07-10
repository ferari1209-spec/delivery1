@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo === 배송 경로 최적화 - GitHub 배포용 푸시 ===
echo.

where git >nul 2>&1
if errorlevel 1 (
    echo [오류] Git이 설치되어 있지 않습니다.
    echo https://git-scm.com/download/win 에서 설치 후 다시 실행하세요.
    pause
    exit /b 1
)

if not exist ".git" (
    echo Git 저장소 초기화...
    git init
    git branch -M main
)

echo.
echo 배포 필수 파일 스테이징...
git add app.py requirements.txt .gitignore
git add input_handler.py geocoding.py routing.py optimizer.py
git add pipeline.py visualization.py export.py sample_data.py
git add ai_assistant.py secrets_config.py
git add .streamlit/config.toml .streamlit/secrets.toml.example

echo.
echo packages.txt 가 GitHub에 남아 있으면 삭제합니다...
git rm --cached packages.txt 2>nul
if exist packages.txt del /f packages.txt

echo.
git status

echo.
echo === 다음 단계 ===
echo 1. 아직 remote가 없다면:
echo    git remote add origin https://github.com/사용자명/delivery.git
echo 2. 커밋:
echo    git commit -m "Fix Streamlit Cloud deploy"
echo 3. 푸시:
echo    git push -u origin main
echo.
echo GitHub 웹에서 packages.txt 파일이 보이면 직접 삭제하세요!
echo.
pause
