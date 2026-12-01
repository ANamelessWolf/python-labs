@echo off
REM Wrapper de spotify.py. Puedes copiarlo a Z:\bin: usa rutas absolutas.
REM   spotify                       -> menu interactivo
REM   spotify --list                -> lista playlists de Inputs
REM   spotify --list --remote       -> lista playlists de la cuenta de Spotify
REM   spotify --sync NOMBRE         -> sube una playlist de Inputs a Spotify
REM   spotify --sync-all            -> sube todas las playlists de Inputs
REM   spotify --download NOMBRE     -> baja una playlist de Spotify a Inputs
REM   spotify --copy youtube NOMBRE -> copia a yt-music-playlist y ejecuta ytmusic-sync --sync
REM   spotify --setup-auth          -> credenciales y login de Spotify

setlocal
SET "APP_DIR=Z:\dev\py\python-labs\spotify-playlist"

CALL "C:\Users\migue\anaconda3\Scripts\activate.bat" "C:\Users\migue\anaconda3"
CALL conda activate spotify-env
IF ERRORLEVEL 1 (
    echo Error: no se pudo activar el entorno conda "spotify-env" 1>&2
    exit /b 1
)

SET "PYTHONIOENCODING=utf-8"
python "%APP_DIR%\spotify.py" %*
endlocal & exit /b %ERRORLEVEL%
