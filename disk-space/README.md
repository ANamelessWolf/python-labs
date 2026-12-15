# disk-space

App de consola para encontrar en qué se va el espacio de un disco. Escanea una unidad o carpeta **una sola vez** y
luego te deja navegar sus subcarpetas, ordenadas de mayor a menor. Cada vez que entras a una subcarpeta ves su
total al instante, sin volver a escanear:

```
DISKSPACE C:
┌─ C:\ ─────────────────────────────────────────────────────────────────────┐
│ En disco: 1.61 TB                                                         │
│ Contenido: 2,688,423 archivos · 410,512 carpetas                          │
│ Unidad:   1.76 TB usados de 1.82 TB · 54.88 GB libres (97.1% lleno)       │
│ Sin contabilizar: 165.54 GB  (archivos de sistema, puntos de restauración…) │
└───────────────────────────────────────────────────────────────────────────┘
# │ Carpeta              │    Tamaño │    % │                          │ Archivos
──┼──────────────────────┼───────────┼──────┼──────────────────────────┼─────────
1 │ Program Files (x86)  │ 777.00 GB │ 47.1 │ ███████████░░░░░░░░░░░░░ │  ...
2 │ Users                │ 641.29 GB │ 38.9 │ █████████░░░░░░░░░░░░░░░ │  ...
...
> 2          ← entra a C:\Users y muestra su desglose
```

## Instalación

Solo necesita `rich`; usa el ambiente conda `tmdb` (ver [tmdb-updates](../tmdb-updates/README.md)). Cualquier
Python 3.10+ con `pip install -r requirements.txt` también sirve (con 3.12+ las junctions se detectan mejor).

`DISKSPACE.bat` activa el ambiente y corre `diskspace.py`; usa rutas absolutas, así que puedes copiarlo a `Z:\bin`.

## Uso

```bat
DISKSPACE C:                    :: escanea C:\ y abre el navegador
DISKSPACE "D:\Juegos" -n 40     :: muestra hasta 40 subcarpetas por nivel (default 25)
DISKSPACE C: --save             :: escanea y guarda el resultado en cache\C.json.gz
DISKSPACE --load                :: abre el último escaneo guardado, sin volver a escanear
DISKSPACE --load C:\Users       :: igual, empezando directamente en C:\Users
DISKSPACE C:\Users --no-nav     :: solo imprime el reporte (sin navegador)
DISKSPACE C:\Users --json       :: resultado en JSON
```

| Opción | Descripción |
|---|---|
| `ruta` | Unidad o carpeta (`C:` equivale a `C:\`). Sin ruta: la carpeta actual. Con `--load`: la subcarpeta del escaneo guardado donde empezar |
| `-n`, `--top` | Subcarpetas a mostrar por nivel (default 25; el resto se resume en una fila "… N carpetas más") |
| `-f`, `--files` | Archivos grandes a mostrar con `f` / `--json` (default 20) |
| `--save [archivo]` | Guarda el escaneo (`.json.gz`). Sin archivo: `cache/<ruta>.json.gz` |
| `--load [archivo]` | Abre un escaneo guardado. Sin archivo: el más reciente de `cache/` |
| `--no-nav` | Imprime el reporte y termina (también si la entrada no es una terminal) |
| `--json` | Imprime JSON en stdout (el avance va a stderr) |

### Navegador

| Comando | Acción |
|---|---|
| `3` | Entra a la subcarpeta 3 |
| `nombre` | Entra a la subcarpeta con ese nombre (o la única que empiece así) |
| `..` | Sube un nivel |
| `/` | Regresa a la raíz del escaneo |
| `cd ruta` | Salta a una ruta (absoluta o relativa) dentro del escaneo |
| `f [n]` | Los n archivos más grandes dentro de la carpeta actual (de los 500 más grandes del escaneo) |
| `a` | Muestra todas las subcarpetas / regresa al top |
| `r` | Re-escanea la carpeta actual (después de borrar algo) y actualiza los totales hacia arriba |
| `o` | Abre la carpeta en el Explorador |
| `s [archivo]` | Guarda el escaneo |
| `e` | Carpetas que no se pudieron leer |
| `q` | Salir |

## Qué mide

- **Tamaño en disco**, no tamaño lógico:
  - Los archivos de OneDrive *disponibles en línea* (solo en la nube) no ocupan disco: no se suman, se muestran
    aparte en **Solo en la nube** y en la columna *En la nube*.
  - Los archivos dispersos (*sparse*, p. ej. discos virtuales de emuladores que dicen medir 512 GB) y los
    comprimidos por NTFS se miden con lo que de verdad ocupan.
- **No sigue** enlaces simbólicos ni junctions (si no, carpetas como `C:\Users\All Users` se contarían dos veces).
- **Sin contabilizar** (solo al escanear la raíz de una unidad) = usado según Windows − lo que encontró el escaneo:
  `pagefile.sys`/`hiberfil.sys` bloqueados, `System Volume Information` (puntos de restauración), carpetas sin
  permiso, etc. Corre la terminal como administrador para leer más carpetas. Si sale **Contado de más**, el escaneo
  sumó hard links más de una vez (sobre todo `C:\Windows\WinSxS`).
- `⚠` junto a una carpeta: tiene elementos que no se pudieron leer (`e` para ver cuáles).

El escaneo reparte las carpetas de primer nivel entre 8 hilos; una unidad de ~2.7 millones de archivos tarda
alrededor de 40 s. Guardarlo con `--save` / `s` permite volver con `--load` en segundos.

## Salida en JSON

`DISKSPACE <ruta> --json` (o `--load [archivo] [ruta] --json`) imprime un objeto con la carpeta pedida:

| Campo | Descripción |
|---|---|
| `path`, `scannedAt`, `seconds` | Carpeta, fecha del escaneo (ISO) y duración |
| `sizeBytes` / `size` | Tamaño en disco del subárbol |
| `files`, `folders`, `errors` | Totales del subárbol |
| `cloudBytes` / `cloud` | Bytes solo en la nube (no incluidos en `sizeBytes`) |
| `looseFilesBytes`, `looseFiles` | Archivos que están directamente en la carpeta |
| `disk` | `totalBytes`, `usedBytes`, `freeBytes` (+ legibles) y `unaccountedBytes` (`null` si no es la raíz de la unidad; negativo = contado de más) |
| `children[]` | Top `-n` subcarpetas: `name`, `path`, `sizeBytes`, `size`, `percent`, `files`, `folders`, `cloudBytes`, `errors` |
| `hiddenChildren` | Subcarpetas que no entraron en el top |
| `largestFiles[]` | Top `-f` archivos: `path`, `sizeBytes`, `size` |
