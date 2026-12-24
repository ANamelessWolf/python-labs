# nameless

Guía de los comandos de todos los proyectos de este repositorio. Al correrlo muestra, por proyecto, qué comandos
hay y qué hace cada uno.

## Uso

```bat
nameless                  :: comandos de todos los proyectos
nameless TMDB             :: solo los de un proyecto
nameless spotify NYAA     :: varios; acepta el comando, la carpeta o parte del nombre
nameless --json           :: la guía en JSON (también con proyectos: nameless TMDB --json)
```

Los proyectos que no tienen comando propio (`mkv-cleaner`, `img-scraper`…) muestran la línea de `python` que hay que
correr desde su carpeta y el entorno conda que se debe activar.

Si un proyecto no existe, termina con código 1 y lista los disponibles.

## Instalación

Solo necesita `rich`; usa el entorno conda `tmdb` (ver [tmdb-updates](../tmdb-updates/README.md)). `nameless.bat`
usa rutas absolutas: cópialo a `Z:\bin` para usarlo desde cualquier carpeta.

## Agregar o cambiar comandos

La guía sale de `commands.json`, que se edita a mano: al cambiar las opciones de un proyecto hay que actualizarlo
ahí también.

```json
{
  "name": "TMDB",
  "lab": "tmdb-updates",
  "description": "Qué hace el proyecto",
  "env": "solo si hay que activar el entorno a mano",
  "commands": [
    ["TMDB list", "Lista de series con su status de TMDB"]
  ]
}
```

Si una carpeta del repositorio tiene `README.md` pero no está en `commands.json`, `nameless` lo avisa al final.
