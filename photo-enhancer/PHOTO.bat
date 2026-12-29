@echo off
REM Wrapper de photo_enhancer. Puedes copiarlo a Z:\bin: usa rutas absolutas.
REM   PHOTO run "D:\fotos" --dry-run          -> que le haria a cada foto, sin escribir nada
REM   PHOTO facebook "D:\fotos\downloads"     -> automatico, con el metadata.json de la carpeta
REM   PHOTO faces "D:\fotos\una.jpg"          -> un caso concreto sobre una sola foto
REM   PHOTO variants "D:\fotos\una.jpg"       -> la misma foto con varios casos, lado a lado
REM   PHOTO cases                             -> lista los casos

setlocal
SET "APP_DIR=Z:\dev\py\python-labs\photo-enhancer"

CALL "C:\Users\migue\anaconda3\Scripts\activate.bat" "C:\Users\migue\anaconda3"
CALL conda activate photo-enhancer
IF ERRORLEVEL 1 (
    echo Error: no se pudo activar el entorno conda "photo-enhancer"
    exit /b 1
)

SET "PYTHONIOENCODING=utf-8"
SET "PYTHONPATH=%APP_DIR%"
python -m photo_enhancer %*
endlocal & exit /b %ERRORLEVEL%
