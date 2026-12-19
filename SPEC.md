# reelgen: de una idea a un reel viral con un solo comando

## Objetivo

```bash
reel "los pulpos tienen tres corazones"
```

genera, sin ningun paso manual, un `reel.mp4` vertical listo para subir: guion optimizado para retencion, voz, imagenes, subtitulos palabra a palabra y montaje.

El pipeline actual ya funciona y esta probado a mano (carpeta `legacy/`: `guion.json`, `imagenes.py`, `subtitulos.py`, `montaje.py`). Este proyecto lo convierte en una herramienta automatica, reanudable y versionada. **Reutiliza la logica de `legacy/` siempre que puedas**, sobre todo el montaje con ffmpeg y el formato ASS, que ya estan validados.

## Entorno del usuario

- Fedora 44, RTX 5060 Ti 16 GB (Blackwell, `sm_120`), driver 620.85, ffmpeg de RPM Fusion con libx264 y h264_nvenc.
- `uv` instalado. Claude Code instalado y con sesion iniciada (suscripcion).
- PyTorch debe ser una build **cu128 o superior**. Con builds mas antiguas falla en Blackwell.
- Problemas ya encontrados y resueltos (no repetirlos):
  - `torchaudio.save()` en versiones nuevas exige `torchcodec`. Para escribir audio usa `soundfile` o ffmpeg.
  - Los avisos `_POSIX_C_SOURCE redefined` de Triton son inofensivos.

## Flujo

```
idea ─► 1 guion ─► 2 voz ─► 3 subtitulos ─► 4 imagenes ─► 5 montaje ─► reel.mp4
         (LLM)    (ElevenLabs)  (Whisper GPU)   (OpenRouter)   (ffmpeg)
```

Las imagenes (4) no dependen de la voz, pueden ir en paralelo con 2-3.

### 1. Guion (LLM con backend elegible)

Dos backends, intercambiables con `--llm` o `config.toml`:

- **`claude` (por defecto):** Claude Code en modo headless, usando la suscripcion del usuario para no gastar creditos de OpenRouter. Algo como `claude -p "<prompt>" --output-format json --model sonnet`, sin herramientas y en un solo turno. Comprueba los flags exactos con `claude --help`. Lee el texto del campo `result` del JSON.
- **`openrouter`:** `POST https://openrouter.ai/api/v1/chat/completions`, con el modelo configurable (por defecto un Claude Sonnet).

Ambos implementan la misma interfaz (`generar_guion(idea, cfg) -> Guion`). La salida se valida con **pydantic** contra este esquema:

```json
{
  "titulo": "string corto",
  "gancho": "primera frase, igual que escenas[0].texto",
  "estilo": "estilo visual comun en ingles para todos los prompts de imagen",
  "escenas": [{"texto": "frase narrada en espanol", "prompt": "descripcion de imagen en ingles"}],
  "descripcion": "texto para el post",
  "hashtags": ["..."]
}
```

Si el JSON no valida o incumple las reglas de abajo, se reintenta hasta 2 veces y se le pasan al LLM los errores concretos ("tienes 128 palabras, el maximo es 100").

**Reglas del guion (van en el prompt de sistema, en `prompts/guion.md`, editable y versionado):**

- Duracion objetivo de 30-35 s. Con la voz de ElevenLabs se ha medido ~2,9 palabras/s, asi que el objetivo son **85-100 palabras en total** (configurable: `duracion_objetivo_s`, `palabras_por_segundo`).
- **Gancho** en la primera frase: 12 palabras como maximo, un dato sorprendente o una pregunta que abra curiosidad. Nada de presentaciones ("Hola", "Hoy te voy a contar").
- **9-12 escenas** de 5-12 palabras cada una. Una idea por escena; cada escena dura 2-4 s en pantalla.
- Estructura: gancho → escalada (cada dato mas sorprendente que el anterior) → giro ("pero lo mas loco...") → **cierre en bucle** que enlaza con la primera frase, para que el reel se vuelva a ver.
- Sin CTA de relleno ("dale like", "siguenos").
- Espanol de Espana, hablado y natural. Numeros escritos en letra para que la voz los lea bien. Frases cortas.
- **Exactitud:** solo datos bien establecidos. Si la idea no da para datos verificables, el LLM debe decirlo en un campo `aviso` en vez de inventar.
- Prompts de imagen en ingles, concretos y visuales, coherentes con `estilo`, siempre "no text, no letters". Vertical.

### 2. Voz (ElevenLabs por API)

- `POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}` con cabecera `xi-api-key`. Modelo y `voice_id` en config; clave en `.env`.
- El texto es la union de `escenas[].texto`.
- Despues, mide la duracion con ffprobe. Si supera `duracion_max_s` (por defecto 40), acelera con `atempo` hasta un maximo de 1,15x. Si aun asi no cabe, avisa (o vuelve al paso 1 pidiendo un guion mas corto, segun config).
- Opcional para mas adelante: el endpoint `/with-timestamps` de ElevenLabs da alineacion exacta por caracter y podria sustituir a Whisper. **No lo implementes ahora**, solo deja la interfaz preparada.

### 3. Subtitulos (Whisper en GPU)

- `openai-whisper` con el modelo `turbo`, `language="es"`, `word_timestamps=True`, en CUDA (tal como en `legacy/subtitulos.py`).
- Genera `palabras.json` y `subs.ass`: grupos de 3 palabras, la activa en amarillo y un 12 % mas grande, MAYUSCULAS, fuente configurable.
- **Mejora:** corrige la ortografia de los subtitulos con el texto del guion (Whisper puede escribir mal una palabra; los tiempos salen de Whisper y el texto del guion). Basta con una alineacion sencilla con `difflib.SequenceMatcher`.

### 4. Imagenes (OpenRouter)

- Igual que `legacy/imagenes.py`: modelo configurable (por defecto `google/gemini-2.5-flash-image`), `modalities: ["image","text"]`, `image_config.aspect_ratio: "9:16"`, prompt de escena + estilo.
- **4 peticiones en paralelo**, reintentos con backoff ante 429/5xx, y guardado con la extension correcta (png o jpg).
- Si una imagen falla tras los reintentos, el pipeline para con un error claro y se puede reanudar.

### 5. Montaje (motor propio + ffmpeg)

Parte de `legacy/montaje.py` (zoompan alterno, concat, subtitulos quemados, loudnorm a -14 LUFS, musica opcional) con estas mejoras:

- **Escenas largas:** ningun plano dura mas de `plano_max_s` (3 s): una escena mas larga se parte en planos que continuan el mismo movimiento de camara sin saltos (mismo encuadre, el recorrido sigue donde lo dejo el plano anterior). Cambiar el zoom o el encuadre entre planos de la misma imagen se ve como un salto, no como un corte.
- **Motor de render propio** (`render.py`, OpenCV con interpolacion bilineal) en lugar de zoompan: precision subpixel, sin el temblor de ~1 px de los paneos lentos y del golpe de zoom.
- **Parallax** (`[montaje] movimiento = "parallax"`, por defecto): un mapa de profundidad por imagen (paso `profundidad`, Depth Anything V2 small en GPU) desplaza cada pixel en proporcion a su profundidad (`[parallax] amplitud`), con sobreescalado para no ver bordes y el mapa suavizado en los contornos. Mapa casi uniforme: esa escena va con movimiento plano. `movimiento = "plano"` no calcula mapas.
- **Clips por plano** cacheados por huella (`clips/`), con parametros identicos para concatenarlos sin recodificar; golpe de zoom, subtitulos, barra, titular y audio van en una pasada final sobre el video concatenado.
- Musica opcional: si existe `assets/musica/*.mp3`, elige una (o la indicada con `--musica`) y la mezcla a volumen bajo.
- Codificacion `libx264 -preset veryfast -crf 20`, con `h264_nvenc` como opcion en config.

## Arquitectura

Objetivo: una base comoda y extensible. Anadir un proveedor, un paso o un formato de reel debe hacerse sin tocar el resto del codigo. Sin sobreingenieria: nada de colas, servicios ni bases de datos. Un paquete Python bien estructurado.

### Proveedores intercambiables (todos, no solo el LLM)

- Un `Protocol` por capacidad: `LLMProvider`, `TTSProvider`, `ImageProvider`, `Transcriber`, `DepthEstimator`.
- Implementaciones en `providers/<capacidad>/<nombre>.py`: `llm/claude_cli.py`, `llm/openrouter.py`, `tts/elevenlabs.py`, `images/openrouter.py`, `transcribe/whisper.py`, `depth/depth_anything.py` y, para `--dry-run`, un `fake.py` en cada capacidad.
- Un registro sencillo (diccionario nombre → clase) que resuelve el proveedor a partir de la config. Anadir, por ejemplo, `tts/chatterbox.py` o `images/comfyui.py` debe ser crear un fichero y registrarlo.
- Los pasos solo hablan con el `Protocol`, nunca con una API concreta.
- Un cliente HTTP compartido (`httpx`) con timeouts, reintentos con backoff y jitter para 429/5xx, y que no registre nunca cabeceras con claves.

### Pasos con contrato explicito

- Cada paso implementa una interfaz comun: `nombre`, `entradas` (artefactos que lee), `salidas` (artefactos que escribe) y `run(ctx)`.
- El pipeline es una lista ordenada de pasos declarada en un solo sitio. Las dependencias salen de entradas y salidas, de modo que se pueda calcular que rehacer cuando cambia algo. Los pasos independientes (imagenes frente a voz/subtitulos) pueden ejecutarse en paralelo.
- `ctx` contiene la config resuelta, la carpeta del video, el logger y los proveedores.

### Cache por contenido, no por existencia

- Cada paso calcula una huella (hash) de sus entradas reales: los artefactos de los que depende, la parte relevante de la config (modelo, voz, estilo...) y la version de su prompt.
- La huella se guarda en `meta.json`. Un paso se salta solo si su salida existe **y** su huella coincide. Si cambias la voz en la config, se rehacen la voz, los subtitulos y el montaje, pero no el guion ni las imagenes.
- Las imagenes llevan huella por escena: editar el prompt de la escena 5 regenera solo esa imagen.

### Configuracion por capas, validada

- Orden de precedencia, de menor a mayor: valores por defecto en codigo → `config.toml` → preset de formato → overrides del video (`videos/<carpeta>/config.toml`) → variables de entorno → flags de la CLI.
- Todo se valida con **pydantic-settings**. Un error de config falla al arrancar con un mensaje claro, no a mitad del pipeline.
- **Presets de formato** en `formatos/*.toml` (por ejemplo `curiosidad.toml`, `top5.toml`, `historia.toml`): cada uno fija su prompt de guion, duracion, numero de escenas, estilo de subtitulos y estilo visual. Se elige con `--formato`. Asi se crean nuevos tipos de reel sin tocar codigo.
- `reel config` muestra la config final resuelta, indicando de que capa viene cada valor.
- Los secretos solo en `.env` o en el entorno. Nunca en el TOML, en `meta.json` ni en los logs.

### Prompts versionados

- Los prompts en `prompts/` con plantillas (Jinja2 o `string.Template`), con las reglas numericas (palabras, escenas) inyectadas desde la config, no escritas a mano.
- `meta.json` guarda el hash del prompt usado, para comparar resultados entre versiones.

### Observabilidad y costes

- Logging estructurado: consola legible con `rich` y `log.txt` por video. Duracion por paso.
- Cada proveedor informa del coste estimado de cada llamada (tokens, caracteres o imagenes, segun el caso) y el pipeline lo suma en `meta.json` y en el resumen final.
- Errores tipados (`ConfigError`, `ProviderError`, `ValidationError`) con mensajes accionables.

### Calidad del codigo

- Tipado completo y `mypy` (o `pyright`) en modo estricto en `src/`.
- `ruff` para lint y formato, y `pre-commit` con ruff, mypy y pytest rapido.
- GitHub Actions: lint, tipos y tests con `--dry-run` (sin GPU ni claves).
- Los tests de proveedores reales van marcados (`@pytest.mark.integration`) y no se ejecutan por defecto.

## Interfaz

```bash
reel "idea"                       # todo automatico
reel "idea" --revisar             # para tras el guion, abre $EDITOR con guion.json y continua al cerrar
reel "idea" --llm openrouter      # elegir backend de guion
reel "idea" --formato top5        # elegir preset de tipo de reel
reel config                       # ver la config final y de que capa viene cada valor
reel --reanudar videos/<carpeta>  # retoma un video a medias
reel --rehacer imagenes videos/<carpeta>   # regenera un paso y los siguientes
reel --rehacer imagen:5 videos/<carpeta>   # regenera solo la imagen de la escena 5 y remonta
reel "idea" --dry-run             # backends falsos: sin APIs ni GPU, para probar el flujo
```

Al terminar, imprime la ruta del mp4, la duracion, el numero de escenas y el coste estimado.

## Estructura

```
reelgen/
  pyproject.toml        # uv; entry point "reel"; torch desde el indice cu128
  config.toml           # valores por defecto del usuario
  .env.example          # OPENROUTER_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID
  formatos/             # presets de tipo de reel (curiosidad.toml, top5.toml...)
  prompts/              # plantillas de prompt versionadas
  src/reelgen/
    cli.py              # typer
    config.py           # pydantic-settings, capas y presets
    modelos.py          # pydantic: Guion, Escena, Palabra, Meta
    pipeline.py         # orden de pasos, dependencias, cache por huella, paralelismo
    errores.py  http.py  log.py  costes.py
    pasos/              # guion.py voz.py subtitulos.py imagenes.py montaje.py
    providers/
      base.py           # Protocols y registro
      llm/              # claude_cli.py openrouter.py fake.py
      tts/              # elevenlabs.py fake.py
      images/           # openrouter.py fake.py
      transcribe/       # whisper.py fake.py
  assets/musica/
  tests/
  legacy/               # scripts originales, solo como referencia
  videos/               # en .gitignore
```

- Cada video vive en `videos/AAAA-MM-DD-HHMM-<slug>/`: `idea.txt`, `guion.json`, `voz.mp3`, `palabras.json`, `subs.ass`, `img_XX.*`, `reel.mp4`, `meta.json` (modelos usados, tiempos por paso, coste estimado) y `log.txt`.
- **Reanudable:** cada paso se salta si su salida ya existe y es valida. Escritura atomica (fichero temporal y luego rename) para no dejar salidas a medias.
- En `pyproject.toml`, torch y whisper desde el indice de PyTorch cu128 con `[[tool.uv.index]]` explicito y `[tool.uv.sources]`. Tras `uv sync` hay que poder comprobar que `torch.cuda.get_arch_list()` incluye `sm_120`.
- Instalacion global del comando: `uv tool install -e .` o un alias documentado en el README.

## Calidad

- Tests con pytest para la logica pura: validacion del guion, mapeo de escenas a tiempos, generacion del ASS, correccion de subtitulos con el guion y division de escenas largas.
- `--dry-run` con backends falsos (guion fijo, voz sintetica con ffmpeg `sine`, imagenes `testsrc2`, palabras repartidas uniformemente), para validar el flujo completo sin gastar.
- Logs legibles por paso. Errores con mensaje accionable ("Falta ELEVENLABS_API_KEY en .env").
- README: instalacion, configuracion de claves, ejemplos de uso y como cambiar la voz o el prompt del guion.

## UX

Prioridad: un video es el montaje de sus piezas (guion, voz, imagenes, musica). Se puede generar, sustituir o congelar cualquiera de ellas y reensamblar con fluidez.

### Origen de cada pieza

- Cada pieza tiene un **origen**: `generado`, `manual` (la aporta el usuario) o `fijado` (generada, pero congelada).
- `manual` y `fijado` se tratan como **entradas**: su huella es su contenido y el pipeline no las regenera ni sobrescribe nunca, aunque cambie lo que las generaria. Los dependientes si se recalculan. Si el fichero de una pieza manual/fijada desaparece, el pipeline falla con un error accionable en vez de regenerarla en silencio.
- Piezas: `guion`, `voz`, `imagen:N` (una por escena) y `musica`. El origen se guarda en `meta.json` del video (`origen`; ausente = `generado`).
- Los ficheros manuales se copian dentro de la carpeta del video y se convierten con ffmpeg: audio a mp3 (`voz.mp3`, `musica.mp3`) e imagenes a PNG recortadas a 9:16 (recorte centrado, sin reescalar) si hace falta.
- Si la voz es manual y su transcripcion no coincide con el guion (similitud menor que `subtitulos.umbral_coincidencia`), se avisa y para ese video se desactiva la correccion ortografica: los subtitulos usan el texto de Whisper.
- La musica es opcional y solo puede ser manual: se mezcla a `montaje.vol_musica`.

### Referencia al video

En todos los comandos `[video]` es opcional. Por defecto, el ultimo creado. Acepta una ruta o un fragmento del slug (`cielo`). Si hay varias coincidencias, falla listando las opciones.

### Comandos

```bash
reel "idea" [--hasta paso] [--formato X]   # crear
reel estado [video]                  # pieza, origen, al dia / se rehara, y coste estimado de lo pendiente
reel usar [video] voz <archivo>      # meter una pieza propia y reensamblar
reel usar [video] imagen:5 <archivo>
reel usar [video] musica <archivo>
reel fijar [video] imagen:3 | voz | guion   # congelar una pieza generada
reel soltar [video] <pieza>          # volver a origen generado (una pieza manual se regenerara)
reel rehacer [video] <pieza>         # regenerar (si esta fijada o es manual, pide confirmacion)
reel texto [video]                   # narracion lista para pegar; copia con wl-copy si existe
reel reanudar [video]                # reejecutar con cache
reel abrir [video]                   # xdg-open del reel.mp4
```

- `rehacer` acepta tambien un paso entero (`guion`, `voz`, `subtitulos`, `imagenes`, `montaje`). Con `imagenes` solo se regeneran las de origen `generado`.
- Cualquier comando que cambie algo termina reensamblando; si `[cli] abrir_al_terminar = true` (por defecto) y hay terminal, abre el video.
- Antes de una accion que gasta dinero se muestra que se rehara y el coste estimado. En TTY se pide confirmacion si supera `[cli] confirmar_si_coste_usd` (por defecto 0,20); `--si` no pregunta. Sin TTY no se pregunta.
- Errores propios en una sola linea en rojo con salida 1; traceback solo con `--debug`.

### Flujo de ejemplo

```bash
reel "por que el cielo es azul" --hasta guion
reel texto                          # pego el texto en ElevenLabs con otra voz
reel usar voz ~/Descargas/salva.mp3
reel estado
reel rehacer imagen:4               # no me gusta la 4
reel fijar imagen:2                 # la 2 me encanta, que no se toque
```

## Fases (un commit por fase)

1. Esqueleto del repo, `pyproject`, ruff, mypy, pre-commit, config por capas, modelos pydantic, `Protocol`s y registro de proveedores, pipeline con cache por huella y CLI con `--dry-run` de punta a punta (proveedores falsos y montaje real). Esta fase es la base: tomate el tiempo de dejarla bien antes de conectar APIs.
2. Paso de guion con los dos backends, validacion y reintentos. Probarlo con 3 ideas distintas e iterar el prompt.
3. Voz con ElevenLabs y control de duracion.
4. Whisper y subtitulos con correccion desde el guion.
5. Imagenes en paralelo con reintentos.
6. Mejoras de montaje (division de escenas, musica) y `--revisar`, `--reanudar` y `--rehacer`.
7. Tests, README y un video real generado de principio a fin.
