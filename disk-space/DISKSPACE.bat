@echo off
REM Wrapper de diskspace.py. Puedes copiarlo a Z:\bin: usa rutas absolutas.
REM   DISKSPACE C:                   -> escanea C:\ y abre el navegador (numero = entrar, .. = subir, q = salir)
REM   DISKSPACE "D:\Juegos" -n 40    -> muestra hasta 40 subcarpetas por nivel
REM   DISKSPACE C: --save            -> escanea y guarda en cache\C.json.gz
REM   DISKSPACE --load               -> abre el ultimo escaneo guardado sin volver a escanear
REM   DISKSPACE --load C:\Users      -> igual, empezando en C:\Users
REM   DISKSPACE C:\Users --json      -> resultado en JSON

setlocal
SET "APP_DIR=Z:\dev\py\python-labs\disk-space"

CALL "C:\Users\migue\anaconda3\Scripts\activate.bat" "C:\Users\migue\anaconda3"
CALL conda activate tmdb
IF ERRORLEVEL 1 (
    echo Error: no se pudo activar el entorno conda "tmdb"
    exit /b 1
)

SET "PYTHONIOENCODING=utf-8"
python "%APP_DIR%\diskspace.py" %*
endlocal & exit /b %ERRORLEVEL%
