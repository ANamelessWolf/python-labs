# facebook-tagged

Descarga todas las fotos de Facebook en las que apareces etiquetado (perfil → Fotos → "Fotos en las que apareces"),
incluidas las que subieron otras personas, que la descarga oficial de Facebook no trae.

- Se conecta a un Chrome que abres tú, con la sesión iniciada a mano. No lee tu contraseña ni tus cookies.
- Solo navega y descarga: no da like, no comenta, no etiqueta ni quita etiquetas.
- Solo funciona con tu propio perfil: busca la pestaña "Fotos en las que apareces" / "Photos of You", que Facebook
  solo muestra con ese nombre al dueño.
- Facebook tiene que estar en español o inglés.

## Instalación

```powershell
conda create -n fb-tagged python=3.12
conda activate fb-tagged
cd Z:\dev\py\python-labs\facebook-tagged
pip install -r requirements.txt
```

No hace falta `playwright install`: se usa tu Chrome. Para `--write-metadata` instala además
[ExifTool](https://exiftool.org) y comprueba que `exiftool -ver` responde.

## Uso

### 1. Abrir Chrome

En PowerShell:

```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="$env:LOCALAPPDATA\fb-scraper-profile"
```

En cmd:

```bat
"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="%LOCALAPPDATA%\fb-scraper-profile"
```

Es un perfil aparte del que usas a diario. Mientras esté abierto, cualquier programa de tu equipo puede controlar
esa ventana por el puerto 9222: ciérrala al terminar.

### 2. Iniciar sesión

Entra a Facebook en esa ventana. La sesión queda guardada en el perfil para la próxima vez. Deja la ventana abierta y
sin minimizar.

### 3. Comprobar que encuentra las fotos

```powershell
python fb_tagged.py --profile https://www.facebook.com/tu.perfil --dry-run
```

### 4. Probar con 3

```powershell
python fb_tagged.py --profile https://www.facebook.com/tu.perfil --limit 3
```

Revisa las imágenes y `downloads\metadata.json`: resolución, fecha, autor y descripción.

### 5. Recorrido completo

```powershell
python fb_tagged.py --profile https://www.facebook.com/tu.perfil
```

Solo las pausas (3 a 8 s entre fotos, 1 a 2 min cada 50) suman unas 2 horas por cada 1000 fotos; aparte está lo que
tarde en cargar cada página. Puedes
cortarlo con Ctrl+C y repetir el comando: continúa donde quedó.

## Opciones

| Opción | Descripción |
|---|---|
| `--profile URL` | URL de tu perfil (`facebook.com/nombre` o `profile.php?id=…`). Obligatoria |
| `--out RUTA` | Carpeta de salida (default `downloads`). Si está dentro del repositorio, añádela a `.gitignore` |
| `--limit N` | Procesa como máximo N fotos. Deja de buscar al juntar N pendientes, así que "Encontradas" es parcial |
| `--dry-run` | Solo lista los fbids y cuántos faltan; no descarga ni escribe nada |
| `--write-metadata --me "Nombre"` | Escribe los metadatos en los JPG, también en los ya descargados que no los tengan |

Códigos de salida: 0 terminó, 1 error de configuración, 2 se detuvo antes de acabar.

## Archivos

- `downloads\<YYYYMMDD o sin-fecha>_<fbid>.jpg`: nunca se sobrescriben. Si Facebook entrega PNG o WebP se convierte a
  JPG (calidad 95); los JPG se guardan intactos.
- `downloads\metadata.json`: `fbid`, `url`, `archivo`, `fecha` (ISO, con hora solo si Facebook la muestra),
  `quien_publica`, `descripcion`, `descargado_en`. Lo que no se pudo leer queda en `null`.
- `state.json`: fotos hechas y fallidas. Es único, no depende de `--out`. Lo hecho no se repite aunque muevas o borres
  las fotos; las fallidas se reintentan al final de la siguiente ejecución. Para empezar de cero, bórralo.

Una fecha aproximada ("3 d", "2 sem") sin fecha completa en el tooltip se guarda como `sin-fecha`, para no inventar el
día.

### Metadatos dentro del JPG

| Campo | Valor |
|---|---|
| `DateTimeOriginal`, `CreateDate` | Fecha de la publicación (00:00:00 si no se conoce la hora) |
| `XMP-dc:Description`, `ImageDescription` | Descripción + "Publicada por … en Facebook" |
| `XMP-iptcExt:PersonInImage` | El nombre de `--me` |
| `XMP-dc:Subject` | `Facebook` |

## Si se detiene

Ante un checkpoint, un captcha, "Estás yendo demasiado rápido" o la sesión cerrada, guarda el progreso, avisa y deja la
pestaña abierta para que veas qué pide Facebook. También se detiene tras 5 fotos seguidas fallidas. Resuélvelo a mano,
espera (si fue por ritmo, mejor varias horas) y repite el comando.

Si Facebook cambia los textos de la página, se ajustan en las constantes del principio de `fb_tagged_app\browser.py`.

## Pruebas

```powershell
python -m pytest
```

Cubren lo que no necesita navegador: URLs, fechas, nombres, reanudación, conversión a JPG y argumentos de ExifTool.
