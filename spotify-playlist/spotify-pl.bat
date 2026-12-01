@echo off
REM Wrapper de spotify.py. Puedes copiarlo a Z:\bin: usa rutas absolutas.
REM   spotify-pl                       -> menu interactivo
REM   spotify-pl --list                -> lista playlists de Inputs
REM   spotify-pl --list --remote       -> lista playlists de la cuenta de Spotify
REM   spotify-pl --sync NOMBRE         -> sube una playlist de Inputs a Spotify
REM   spotify-pl --sync-all            -> sube todas las playlists de Inputs
REM   spotify-pl --download NOMBRE     -> baja una playlist de Spotify a Inputs
REM   spotify-pl --download --all      -> baja todas las playlists + Canciones que te gustan
REM   spotify-pl --copy youtube NOMBRE -> copia a yt-music-playlist y ejecuta ytmusic-sync --sync
REM   spotify-pl --setup-auth          -> credenciales y login de Spotify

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
