@echo off
REM Wrapper de nameless.py. Puedes copiarlo a Z:\bin: usa rutas absolutas.
REM   nameless                  -> comandos de todos los proyectos
REM   nameless TMDB             -> solo los de un proyecto (comando o carpeta, acepta parte del nombre)
REM   nameless --json           -> la guia en JSON
REM Llama directo al Python del entorno "tmdb" (sin conda activate) para que responda al instante.

setlocal
SET "PYTHONIOENCODING=utf-8"
"C:\Users\migue\anaconda3\envs\tmdb\python.exe" "Z:\dev\py\python-labs\nameless\nameless.py" %*
endlocal & exit /b %ERRORLEVEL%
