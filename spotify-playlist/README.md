# spotify-playlist

App de consola que sincroniza playlists definidas en JSON (`Inputs/`) con tu cuenta de Spotify. Usa el mismo formato de playlist que [yt-music-playlist](../yt-music-playlist/README.md), así que una playlist puede pasar de un servicio al otro.

- **Subir** (`--sync`): busca una playlist tuya por `spotifyId` o por nombre. Si no existe la crea; si existe reemplaza su contenido (misma URL).
- **Bajar** (`--download`): guarda una playlist de tu cuenta en `Inputs/<nombre>.json`. Con `--download --all` baja todas, incluidas tus *Canciones que te gustan*.
- **Copiar** (`--copy youtube`): copia el JSON local a `yt-music-playlist/Inputs` y ejecuta `ytmusic-sync --sync <nombre>`.

## Instalación

Usa el mismo ambiente conda que [spotify-analysis](../spotify-analysis/readme.md):

```bat
conda activate spotify-env
pip install -r requirements.txt
```

(o bien `conda create -n spotify-env python=3.10` + `pip install -r requirements.txt`)

## Configuración

Al primer uso se genera `config/settings.json` a partir de `config/settings.example.json` (ignorado en git):

| Clave | Descripción |
|---|---|
| `client_id`, `client_secret` | Credenciales de tu app en el [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) |
| `redirect_uri` | Debe estar registrado en la app (default `http://127.0.0.1:8888/callback`, el mismo de spotify-analysis) |
| `token_cache` | Dónde se guarda el token de sesión (`cache/token_cache.json`) |
| `inputs_dir` | Carpeta de playlists (default `Inputs`) |
| `default_privacy` | `PUBLIC` crea playlists públicas; `PRIVATE` / `UNLISTED`, privadas |
| `market` | Mercado para la búsqueda (`from_token` = el país de tu cuenta; vacío = ninguno) |
| `min_title_similarity` | Umbral 0–1 para aceptar un resultado de búsqueda |
| `use_search_cache` | Guarda las búsquedas en `cache/search_cache.json` |
| `download_liked_songs` | `--download --all` también baja tus *Canciones que te gustan* (default `true`) |
| `liked_songs_name` | Nombre de la playlist local para las *Canciones que te gustan* |
| `ytmusic.inputs_dir`, `ytmusic.command` | Carpeta `Inputs` y `.bat` de yt-music-playlist, para `--copy youtube` |

### Autenticación

Si `client_id` / `client_secret` están vacíos se toman, en este orden, de:

1. Las variables de entorno `SPOTIPY_CLIENT_ID` / `SPOTIPY_CLIENT_SECRET`.
2. `../spotify-analysis/.env` (misma app).
3. Un prompt en consola.

Después se guardan en `config/settings.json`. La primera vez que un comando necesita la cuenta se abre el navegador para iniciar sesión en Spotify. El token queda en `cache/` y se renueva solo.

```bat
spotify-pl --setup-auth   :: cambiar credenciales y/o volver a iniciar sesión
```

> Las apps en *Development Mode* requieren que el dueño tenga Premium, y las cuentas que la usan deben estar registradas en *User Management* del dashboard.

## Formato de playlist

El esquema está en [Assets/playlist.schema.json](Assets/playlist.schema.json) y la plantilla en [Assets/playlist.example.json](Assets/playlist.example.json):

```json
{
  "name": "Radiohead",
  "description": "Lo mejor de Radiohead",
  "privacy": "PRIVATE",
  "songs": [
    { "title": "Paranoid Android", "artist": "Radiohead", "album": "OK Computer" },
    { "title": "True Love Waits", "artist": "Radiohead" }
  ]
}
```

- `title` y `artist` son obligatorios; `album` es opcional.
- `spotifyId` en la playlist: si es tuya, se usa en lugar de buscarla por nombre. En una canción, se omite la búsqueda.
- `youtubeId` / `videoId` son de yt-music-playlist y aquí se ignoran (y viceversa). `--download` agrega los ids.

## Búsqueda de canciones

1. `track:"título" artist:"artista" album:"álbum"`, luego sin álbum y luego texto libre `título artista`.
2. Se elige el resultado cuyo artista coincide y con mejor similitud de título, priorizando el álbum indicado. Si `artist` trae varios (`"A, B"`, `feat.`), busca con el primero y acepta cualquiera.
3. Las canciones no encontradas se reportan en consola y se omiten.

## Uso

```bat
spotify-pl                          :: menú interactivo
spotify-pl --list                   :: playlists de Inputs
spotify-pl --list --remote          :: playlists de tu cuenta (propias y seguidas)
spotify-pl --sync Radiohead         :: Inputs -> Spotify (nombre, archivo o número)
spotify-pl --sync-all
spotify-pl --download Radiohead     :: Spotify -> Inputs (nombre, número de --list --remote, id o URL)
spotify-pl --download --all         :: todas tus playlists propias/colaborativas + Canciones que te gustan
spotify-pl --copy youtube Radiohead :: Inputs -> yt-music-playlist/Inputs + ytmusic-sync --sync Radiohead
```

- `--download` sobrescribe el JSON local si ya hay uno con el mismo nombre de playlist.
- `--download --all` omite las playlists que solo sigues (Spotify no deja leer sus canciones). Si dos playlists tienen el mismo nombre, la segunda se guarda como `Nombre (2)`. Un error en una playlist no detiene las demás.
- En el menú, opción 5, escribe `todas` para bajar todas.
- `--copy` usa siempre el JSON local. Para mandar una playlist de tu cuenta a YouTube Music: `--download` y después `--copy youtube`.
- Si la app responde `403 Active premium subscription required`, el dueño de la app en el Developer Dashboard no tiene Premium (requisito de Spotify desde febrero 2026). Al activarlo, puede tardar unas horas en volver a funcionar.
- El sentido contrario (YouTube Music → Spotify) es `ytmusic-sync --copy spotify <nombre>`.

Menú:

```
1. Listar playlists de Inputs
2. Seleccionar playlist a subir
3. Sincronizar todas las playlists
4. Listar playlists de la cuenta
5. Bajar playlist de la cuenta
6. Copiar playlist a YouTube Music
7. Salir
```

Para usarlo desde cualquier lugar copia `spotify-pl.bat` a `Z:\bin` (usa rutas absolutas).

## Notas sobre la API de Spotify

- Desde febrero de 2026 las apps en Development Mode usan `/playlists/{id}/items` y `/me/playlists` en lugar de los endpoints anteriores. spotipy 2.25 todavía usa los viejos, por eso [spotify_app/api.py](spotify_app/api.py) usa spotipy solo para el login y llama las rutas nuevas directamente ([guía de migración](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)).
- Solo se pueden leer las canciones de playlists propias o colaborativas: `--download` de una playlist seguida falla con un aviso.
- La búsqueda devuelve máximo 10 resultados por consulta.
- A diferencia de yt-music-playlist no hay `replace_mode: recreate`: la playlist siempre se reemplaza en su lugar (misma URL).

## Estructura

```text
spotify-playlist/
├── spotify.py / spotify-pl.bat   # punto de entrada
├── config/settings.example.json
├── Assets/                    # esquema y plantilla (formato compartido)
├── Inputs/                    # tus playlists (ignorado en git)
├── cache/                     # token y caché de búsquedas (ignorado en git)
└── spotify_app/
    ├── config.py   # settings.json y credenciales
    ├── api.py      # cliente de Spotify (endpoints 2026)
    ├── local.py    # leer/validar/guardar playlists de Inputs
    ├── finder.py   # búsqueda de canciones
    ├── sync.py     # sincronizar, listar, bajar, copiar a YouTube Music
    └── cli.py      # argumentos y menú
```
