@echo off
REM ===================================================================
REM  Reinmann 2 saatlik kesintisiz kosu — TAMAMEN AYRIK (detached)
REM
REM  Bu dosya schtasks ile planlanir. Boylece OpenCode kabugu
REM  olse/kapatilsa da kosu DEVAM eder.
REM
REM  Onceki iki kosu ~55 dakikada DIŞARIDAN sonlandirildi. Kanit
REM  yoktu; bu yontem o riski ortadan kaldirir.
REM
REM  Cikti: reports/run/rapor-<tarih>.txt  (her tur guncellenir)
REM         reports/run/heartbeat.txt      (canlilik)
REM ===================================================================
setlocal
cd /d "%~dp0.."
title Reinmann 2h

echo [%date% %time%] kosu basliyor...
.venv\Scripts\python.exe -u ops\run_2h.py --sure 120 > "reports\run\kosu.log" 2>&1
echo [%date% %time%] kosu bitti. exit=%ERRORLEVEL%
REM exit kodu her zaman 0: asil sonuc rapor dosyasinda.
exit /b 0
