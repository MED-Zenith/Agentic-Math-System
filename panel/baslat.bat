@echo off
REM ===================================================================
REM  Reinmann canli panel — cift tikla
REM
REM  1) Ollama ayakta mi diye bakar (kapaliysa baslatir)
REM  2) Panel sunucusunu baslatir + tarayiciyi acar
REM  3) GERCEK ajanlari calistirir (kuru/sahte dalga YOK)
REM
REM  ONCEDEN SAhte bir dalga gosteriliyordu; panelde gercek veri
REM  varken sahte veri gormek yaniltici. Artik yok.
REM
REM  Kapatmak icin bu pencereyi kapat.
REM ===================================================================
setlocal
cd /d "%~dp0.."
title Reinmann Panel

echo.
echo   Reinmann canli panel baslatiliyor...
echo.

REM --- Ollama ---------------------------------------------------------
where ollama >nul 2>&1
if errorlevel 1 (
  echo   [UYARI] ollama bulunamadi. Ajanlar CALISMAZ.
  echo          Paneli yine de gorebilirsin (bos olur).
  set OLLAMA_OK=0
) else (
  curl -s --max-time 3 http://localhost:11434/api/tags >nul 2>&1
  if errorlevel 1 (
    echo   ollama kurulu ama KAPALI. Baslatiliyor...
    start "" ollama serve
    timeout /t 5 /nobreak >nul
    curl -s --max-time 3 http://localhost:11434/api/tags >nul 2>&1
    if errorlevel 1 (
      set OLLAMA_OK=0
      echo   [HATA] ollama acilmadi.
    ) else (
      set OLLAMA_OK=1
      echo   ollama ayakta.
    )
  ) else (
    set OLLAMA_OK=1
    echo   ollama ayakta.
  )
)

REM --- Python yolu -----------------------------------------------------
set PYU=
if exist ".venv\Scripts\python.exe" (
  set PYU=.venv\Scripts\python.exe
) else (
  set PYU=python
)
echo   python: %PYU%

REM --- Panel -----------------------------------------------------------
start "Reinmann Panel (sunucu)" cmd /k "%PYU% panel\serve.py --ac"
timeout /t 3 /nobreak >nul

REM --- Gercek ajanlar --------------------------------------------------
if "%OLLAMA_OK%"=="1" (
  echo.
  echo   GERCEK ajanlar calistiriliyor. Her tur 5-8 dk surebilir
  echo   (laptop CPU, Ollama). Durdurmak icin Ctrl+C.
  echo.
  %PYU% panel\orchestrator.py --loop 5
) else (
  echo.
  echo   [BILGI] ollama yok — ajanlar calistirilmadi.
  echo           Panel acik: http://localhost:8765
  echo           Model kurmak icin:  start.bat
)

echo.
echo   Panel: http://localhost:8765
echo   Kapatmak icin bu pencereyi kapatin.
pause
