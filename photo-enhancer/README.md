# photo-enhancer

Mejora fotos con modelos de IA que corren en tu equipo, optimiza el JPG y escribe metadatos. Trabaja con una carpeta o
con una sola foto.

- Los originales nunca se modifican: todo se escribe en otra carpeta.
- Cada paso se aplica solo si la foto lo necesita.
- Prioriza la fidelidad: las caras se mezclan con el original y la intensidad es ajustable.

## Instalación

```powershell
cd Z:\dev\py\python-labs\photo-enhancer
conda env create -f environment.yml
conda activate photo-enhancer
python -m photo_enhancer download-models
```

Necesita una GPU NVIDIA (probado en una RTX 5070 de 12 GB); con `--device cpu` funciona, pero mucho más lento. Los
modelos ocupan 1.6 GB en `models\` y se verifican con SHA-256.

`PHOTO.bat` activa el entorno y equivale a `python -m photo_enhancer`: cópialo a `Z:\bin` para usarlo desde cualquier
carpeta.

## Uso

```bat
PHOTO facebook "D:\fotos\downloads" --dry-run             :: qué haría, sin escribir nada
PHOTO facebook "D:\fotos\downloads" --limit 10 --compare  :: probar 10 con original y resultado lado a lado
PHOTO facebook "D:\fotos\downloads"                       :: todas; al repetirlo continúa donde quedó
PHOTO faces "D:\fotos\una.jpg"                            :: un caso concreto sobre una foto
PHOTO variants "D:\fotos\una.jpg"                         :: la misma foto con varios casos, en una sola imagen
```

La ruta también se puede dar con `--path`.

### Comandos

| Comando | Para qué | Salida |
|---|---|---|
| `run` | Automático: a cada foto, solo lo que necesita | `enhanced\` |
| `facebook` | Igual, con el `metadata.json` de [facebook-tagged](../facebook-tagged/README.md) | `enhanced\facebook\` |
| `faces` | Retratos: artefactos JPG y caras | `enhanced\faces\` |
| `faces-soft` | Caras con máxima fidelidad y más textura | `enhanced\faces-soft\` |
| `old` | Viejas o escaneadas: artefactos, ruido, luz, escalado y caras | `enhanced\old\` |
| `dark` | Oscuras: ruido y luz | `enhanced\dark\` |
| `night` | Noche o fiesta con flash débil: quita velo, tinte y ruido, y da luz según la piel | `enhanced\night\` |
| `blurry` | Movidas | `enhanced\blurry\` |
| `compressed` | Artefactos de compresión | `enhanced\compressed\` |
| `upscale` | Solo escalar | `enhanced\upscale\` |
| `optimize` | Sin IA: JPG y metadatos | `enhanced\optimize\` |
| `share` | Para compartir: automático, sin nombres, descripción, URL ni GPS | `enhanced\share\` |
| `variants` | Aplica varios casos (`--cases faces,old`) y los pone juntos | `enhanced\variants\` |
| `analyze` | Medidas de cada foto y qué necesita | no escribe nada |
| `cases` | Lista los casos y sus ajustes | |
| `download-models` | Descarga los que falten | `models\` |

Un caso es un conjunto de opciones: cualquiera se puede cambiar (`PHOTO old foto.jpg --face-strength 0.2`). También en
los casos cada paso se aplica solo si hace falta; `--force` lo aplica siempre. `variants` ya fuerza los pasos.

Los casos se definen en `photo_enhancer\settings.py`.

### Pasos

| Paso (`--steps`) | Cuándo | Con qué |
|---|---|---|
| `jpeg` | Bloques de compresión visibles | FBCNN |
| `denoise` | Ruido en las zonas lisas | SCUNet PSNR |
| `deblur` | Poca nitidez con una dirección dominante | NAFNet GoPro |
| `light` | Foto oscura | Gamma + CLAHE sobre la luminancia |
| `night` | Solo si se pide (caso `night`), con piel oscura o verdosa | Curvas y ganancias guiadas por la piel, sin IA |
| `upscale` | Lado largo menor a `--min-side` | Real-ESRGAN x2plus |
| `face` | Caras de frente de 64 a 400 px de ancho | CodeFormer o GFPGAN |
| `finish` | Solo si se pide (caso `night`) | Contraste local, color y grano fino, sin IA |

Los umbrales están al principio de `photo_enhancer\analyze.py`, calibrados con fotos de Facebook.

### Opciones

| Opción | Default | Descripción |
|---|---|---|
| `--output` | `enhanced` | Carpeta de salida |
| `--recursive` | no | Incluir subcarpetas |
| `--limit` | | Máximo de fotos |
| `--overwrite` | no | Rehacer salidas existentes |
| `--dry-run` | no | Solo mostrar el plan |
| `--compare` | no | Guardar original y resultado juntos en `compare\` |
| `--report` | `report.json` | Resultado y pasos por foto, en la carpeta de salida |
| `--steps` | `auto` | `auto`, `none` o lista: `jpeg,denoise,deblur,light,night,upscale,face,finish` |
| `--force` | no | Aplicar los pasos elegidos aunque la foto no los necesite |
| `--strength` | 0.8 | Mezcla de artefactos, ruido, movimiento y escalado con el original |
| `--detail` | 0 | Textura original que se conserva al quitar ruido y escalar. El caso `night` usa 0.4 |
| `--color` | 1.4 | Color del paso `finish`; `1` no lo cambia |
| `--grain` | 1.2 | Grano fino del paso `finish`; `0` lo quita |
| `--scale` | `auto` | `1` no escala, `2` escala siempre |
| `--min-side` | 1500 | Escalar si el lado largo es menor |
| `--max-side` | 0 | Reduce las fotos más grandes; `0` no reduce. El caso `night` usa 1600 |
| `--face-model` | `codeformer` | `codeformer`, `gfpgan` o `none` |
| `--fidelity` | 0.8 | CodeFormer: más alto, más fiel |
| `--face-strength` | 0.5 | Mezcla de la cara restaurada |
| `--texture` | 0.3 | Textura original recuperada |
| `--min-face` | 64 | No restaurar caras más angostas (px): son las que más cambian |
| `--protect-face` | 100 | El escalado y `deblur` no redibujan caras más angostas (px) ni borrosas; `0` lo desactiva |
| `--quality` | 90 | Calidad JPG |
| `--max-size-kb` | | Baja la calidad hasta cumplir, con mínimo 75 |
| `--mode` | `generic` | `generic` o `facebook` |
| `--metadata` | `metadata.json` de la carpeta | JSON del modo facebook |
| `--tz` | `-06:00` | Zona de `fecha` |
| `--set-file-dates` | no | Fecha del archivo igual a la de la foto |
| `--no-people` | no | Omite nombres, descripción, URL, fbid y GPS, también los que traiga el original |
| `--author`, `--copyright` | | Campos opcionales |
| `--tile` | 512 | Tamaño de tile; si falta VRAM se reduce solo |
| `--device` | `cuda` | `cuda` o `cpu` |

Códigos de salida: 0 terminó, 1 error de configuración, 2 fallaron algunas fotos, 130 interrumpido.

## Qué esperar

- Una salida existente no se rehace aunque cambies las opciones: el programa avisa y se usa `--overwrite`.
- Si a un JPG no se le aplica ningún paso y recomprimirlo no ahorra al menos 10 %, la salida conserva la imagen original
  sin recomprimir.
- `night` es para fotos oscuras con caras. No redibuja nada para la luz y el color: resta el velo de cada zona, corrige el
  tinte y sube la exposición midiendo la piel. Luego restaura caras con fidelidad 1; `--face-model none` las deja sin IA.
  Reduce a 1600 px porque en estas fotos los píxeles de más son ruido (`--max-side 0` conserva el tamaño).
- Si `night` deja una foto demasiado lisa, sube `--detail` (0.6); si queda ruidosa, bájalo (0.2). En fotos de unos 600 px
  no hay más detalle que recuperar: los poros o el pelo definido que añade una IA generativa son inventados.
- `deblur` está entrenado para movimiento. En fotos desenfocadas mejora poco y puede inventar trazos; en automático se
  aplica pocas veces.
- En grupos, la mayoría de las caras suele quedar por debajo de `--min-face` y no se restaura.
- Las caras lejanas o borrosas quedan suaves a propósito: sin píxeles suficientes, los modelos inventan los rasgos (ojos
  bizcos, pupilas redondas). La protección es gradual hasta `--protect-face`.
- `--no-people` limpia los metadatos, pero no el nombre del archivo: en las fotos de Facebook incluye el fbid. Renómbralas
  antes de compartir. Tampoco compartas `report.json`.

## Metadatos

Se conservan EXIF, IPTC, XMP y perfil de color; la rotación se aplica a la imagen y `Orientation` queda en 1. En modo
facebook la entrada se busca por `archivo` y, si no coincide, por el fbid del nombre:

| JSON | Destino |
|---|---|
| `fecha` | `EXIF:DateTimeOriginal` y `OffsetTimeOriginal`. Es la fecha de publicación, no siempre la de la toma |
| `descripcion` | `EXIF:ImageDescription`, `XMP-dc:Description` |
| `quien_publica` | `EXIF:UserComment`: "Publicado por …" |
| `url`, `fbid` | `XMP-dc:Source`, `XMP-dc:Identifier` |
| `descargado_en` | `EXIF:UserComment`, junto con los modelos y ajustes usados |

## Licencias de los modelos

CodeFormer es solo para uso **no comercial**; `--face-model gfpgan` es la alternativa. Los demás tienen licencias
permisivas (`download-models` muestra la de cada uno).

## Pruebas

```powershell
python -m pytest
```

No necesitan GPU ni modelos; las de metadatos usan ExifTool.
