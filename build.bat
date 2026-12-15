@echo off
cd /d "%~dp0"
echo ==========================================
echo   공문 도우미 exe 만들기
echo ==========================================
echo.
echo [1/4] 필요한 부품 설치 중...
python -m pip install --upgrade -r requirements.txt pyinstaller
if errorlevel 1 (
  echo.
  echo 부품 설치에 실패했습니다. 파이썬이 설치되어 있는지 확인해 주세요.
  pause
  exit /b 1
)
echo.
echo [2/4] 테스트 중...
python -m unittest discover tests
if errorlevel 1 (
  echo.
  echo 테스트에 실패해서 exe를 만들지 않았습니다. 위의 내용을 클로드에게 보여 주세요.
  pause
  exit /b 1
)
echo.
echo [3/4] API 키가 섞이지 않았는지 검사 중...
python check_keys.py
if errorlevel 1 (
  echo.
  echo 위 파일에서 키를 지운 뒤 다시 실행해 주세요. exe를 만들지 않았습니다.
  pause
  exit /b 1
)
echo.
echo [4/4] exe 만드는 중... (몇 분 걸릴 수 있어요)
python -m PyInstaller --noconfirm --clean GongmunDoumi.spec
if errorlevel 1 (
  echo.
  echo exe를 만들지 못했습니다. 위의 오류 내용을 클로드에게 보여 주세요.
  pause
  exit /b 1
)
echo.
echo 완료! dist 폴더에 GongmunDoumi.exe 가 만들어졌습니다.
start "" "dist"
pause
