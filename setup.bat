@echo off
echo Installazione delle dipendenze per la trascrizione audio...

echo.
echo 1. Installazione delle librerie Python...
pip install -r requirements.txt

echo.
echo 2. Verifica installazione FFmpeg...
ffmpeg -version > nul 2>&1
if %errorlevel% neq 0 (
    echo ATTENZIONE: FFmpeg non trovato!
    echo Scarica FFmpeg da: https://ffmpeg.org/download.html
    echo E aggiungi il percorso alle variabili d'ambiente PATH
) else (
    echo FFmpeg trovato!
)

echo.
echo Setup completato! Ora puoi eseguire: python transcribe_audio.py
pause