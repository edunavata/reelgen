# reelgen: de una idea a un reel viral con un solo comando

## Objetivo

```bash
reel "los pulpos tienen tres corazones"
```

genera, sin ningun paso manual, un `reel.mp4` vertical listo para subir: guion, voz, imagenes coherentes, algunas escenas animadas, subtitulos palabra a palabra y montaje.

Desde la fase 1 de calidad (diciembre de 2026) el flujo es el que se probo en `scripts/reel2.py` (fases 0 y 0.5): un guion de una pasada con Opus, la voz con sus tiempos, imagenes con referencias, animacion solo donde hay accion y montaje en Remotion. `legacy/` queda solo como referencia historica.

## Entorno del usuario

- Fedora 44, RTX 5060 Ti 16 GB (Blackwell, `sm_120`), driver 620.85, ffmpeg de RPM Fusion con libx264 y h264_nvenc.
- `uv` instalado. Claude Code instalado y con sesion iniciada (suscripcion).
- Node 22 para Remotion (`npm ci --prefix remotion`). Sin GPU: todo va por API.

## Flujo

```
idea ─► guion ─► personaje ─► imagenes (+ revision) ─► animacion ─► montaje ─► reel.mp4
         (Opus)   (retrato)     (Nano Banana 2, Opus)    (Grok Lite)   (Remotion)
           └──► voz ─► subtitulos ─────────────────────────┘
               (ElevenLabs con tiempos)
```

Voz e imagenes van en paralelo. La animacion necesita las imagenes y la duracion de cada frase.

### 1. Guion (Opus, una pasada)

- Backend `claude` por defecto (`claude -p --model opus --tools ""`, por la suscripcion) u `openrouter`, con la misma interfaz.
- Prompt unico `prompts/guion.md` (Jinja2): pocos principios y un ejemplo. El tono y el ejemplo los pone el preset (`formatos/*.toml`, `[guion] tono` y `ejemplo`). No hay cuotas de palabras ni de escenas por frase: la duracion sale de la voz.
- Principios: el gancho funciona de oido, causa y efecto, frases naturales, una idea bien desarrollada y un **final que es un remate o un giro, nunca una moraleja explicita**.
- Esquema (pydantic):

```json
{
  "titulo": "corto",
  "titular": "2-5 palabras en pantalla durante la primera frase",
  "personaje": "identidad fija del protagonista en ingles, o null",
  "frases": [{"texto": "es", "imagen": "en", "personaje": true, "lugar": "cocina",
              "animacion": "accion fisica concreta en ingles, o null"}],
  "clave": ["palabras literales con golpe"],
  "musica": "un animo del catalogo",
  "descripcion": "...", "hashtags": ["#..."]
}
```

- Solo se anima lo que Opus marca con una accion concreta (2-4 por reel). Las demas frases las mueve el montaje aunque duren mas de 3 s.
- Si el JSON no valida (3-14 frases, ficha si hay personaje, `animacion` no vacia), se reintenta con los errores concretos.

### 2. Voz (ElevenLabs con tiempos)

- `POST /v1/text-to-speech/{voice_id}/with-timestamps`: audio y tiempos por caracter en una llamada; las palabras se reconstruyen de ahi (una palabra acaba en su ultima letra).
- Los silencios de mas de `[voz] pausa_max_s` (0,2 s) se recortan con `silencedetect` + `atrim`/`concat`, y los tiempos se desplazan con los mismos tramos.

### 3. Subtitulos (palabras.json)

- Con la voz generada, los tiempos son los de la voz.
- Con voz manual, un alineador (`[subtitulos] proveedor`): `elevenlabs` (forced alignment, la clave necesita el permiso `forced_alignment`) o `proporcional` (local: reparte por caracteres sobre los tramos con voz). El texto siempre es el del guion.

### 4. Personaje e imagenes (OpenRouter, Nano Banana 2)

- `google/gemini-3.1-flash-image`, 9:16, coste real de `usage.cost`.
- Retrato del protagonista (`personaje.png`) sobre fondo gris liso; va de referencia en las frases con personaje.
- Coherencia de escenario y color: la imagen anterior del mismo `lugar` tambien va de referencia. Se genera por oleadas (primero las que no dependen de otra pendiente), en paralelo dentro de cada una.
- Se recortan los marcos uniformes blancos o negros.
- Revision: Opus ve una hoja numerada y manda rehacer, una vez, las nuevas con anatomia deforme, texto, otro personaje, otro sitio o que no cuentan su frase; ademas dice en que franja de la imagen 1 no tapa el titular. Todo queda en `revision.json`.

### 5. Animacion (OpenRouter, Grok Imagine Lite)

- `POST /api/v1/videos` con la imagen como `first_frame`, `x-ai/grok-imagine-video-1.5-lite` a 720p, sin audio; sondeo de `polling_url` y descarga con la clave (solo a `openrouter.ai`).
- Duracion: la de la frase redondeada hacia arriba (minimo 2 s). Huella por frase (imagen, accion, modelo); un clip se reutiliza mientras dure lo bastante.

### 6. Montaje (Remotion + ffmpeg)

- `remotion/src/Reel.tsx`, 1080x1920 a 30 fps: un plano por frase; los fijos de mas de `plano_max_s` (3 s) se parten en cortes de la misma imagen (abierto/cerrado) con Ken Burns suave; los clips animados con un acercamiento leve.
- Subtitulos con `@remotion/captions`, por frase (nunca cruzan de una a otra), palabra activa en color.
- Titular en la franja libre de caras: la de la revision si es de la imagen 1 actual; si no, la de menos detalle (bordes).
- Golpe de zoom con pop en las palabras `clave`; musica del catalogo por animo (o la tuya) con fundidos.
- Despues, `loudnorm` a -14 LUFS con ffmpeg.

## Arquitectura

Objetivo: una base comoda y extensible. Anadir un proveedor, un paso o un formato de reel debe hacerse sin tocar el resto del codigo. Sin sobreingenieria: nada de colas, servicios ni bases de datos. Un paquete Python bien estructurado.

### Proveedores intercambiables (todos, no solo el LLM)

- Un `Protocol` por capacidad: `LLMProvider` (con imagen opcional), `TTSProvider` (devuelve tiempos), `ImageProvider`, `Alineador`, `VideoProvider`.
- Implementaciones en `providers/<capacidad>/<nombre>.py`: `llm/claude_cli.py`, `llm/codex_cli.py`, `llm/openrouter.py`, `tts/elevenlabs.py`, `images/openrouter.py`, `align/elevenlabs.py`, `align/proporcional.py`, `video/openrouter.py` y, para `--dry-run`, un falso en cada capacidad.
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
- Las imagenes y los clips llevan huella por frase: editar la imagen de la frase 5 regenera solo esa imagen (y su clip si se anima).

### Configuracion por capas, validada

- Orden de precedencia, de menor a mayor: valores por defecto en codigo → `config.toml` → preset de formato → overrides del video (`videos/<carpeta>/config.toml`) → variables de entorno → flags de la CLI.
- Todo se valida con **pydantic-settings**. Un error de config falla al arrancar con un mensaje claro, no a mitad del pipeline.
- **Presets de formato** en `formatos/*.toml` (`curiosidad`, `humor`, `top5`): cada uno fija el tono y un ejemplo de guion (y puede cambiar cualquier otra clave). Se elige con `--formato`.
- Las claves de versiones anteriores se ignoran con un aviso; cualquier otra desconocida es un error.
- `reel config` muestra la config final resuelta, indicando de que capa viene cada valor.
- Los secretos solo en `.env` o en el entorno. Nunca en el TOML, en `meta.json` ni en los logs.

### Prompts versionados

- Un solo prompt de guion, `prompts/guion.md` (Jinja2), con el tono, el ejemplo y los animos del catalogo inyectados.
- `meta.json` guarda el hash del prompt usado, para comparar resultados entre versiones.

### Observabilidad y costes

- Logging estructurado: consola legible con `rich` y `log.txt` por video. Duracion por paso.
- Cada proveedor informa del coste estimado de cada llamada (tokens, caracteres o imagenes, segun el caso) y el pipeline lo suma en `meta.json` y en el resumen final.
- Errores tipados (`ConfigError`, `ProviderError`, `ValidationError`) con mensajes accionables.

### Calidad del codigo

- Tipado completo y `mypy` (o `pyright`) en modo estricto en `src/`.
- `ruff` para lint y formato, y `pre-commit` con ruff, mypy y pytest rapido.
- GitHub Actions: lint, tipos, `tsc` de Remotion, tests y `--dry-run` de punta a punta (sin claves).
- Los tests de proveedores reales van marcados (`@pytest.mark.integration`) y no se ejecutan por defecto.

## Interfaz

```bash
reel "idea"                       # todo automatico
reel "idea" --revisar             # para tras el guion, abre $EDITOR con guion.json y continua al cerrar
reel "idea" --llm openrouter      # elegir backend de guion
reel "idea" --formato top5        # elegir preset de tipo de reel
reel config                       # ver la config final y de que capa viene cada valor
reel reanudar [video]             # retoma un video a medias
reel rehacer [video] imagenes     # regenera un paso y los siguientes
reel rehacer [video] imagen:5     # regenera solo la imagen de la frase 5 y remonta
reel "idea" --dry-run             # backends falsos: sin APIs, para probar el flujo
```

Al terminar, imprime la ruta del mp4, la duracion, el numero de frases y el coste.

## Estructura

```
reelgen/
  pyproject.toml        # uv; entry point "reel"
  config.toml           # valores del usuario
  .env.example          # OPENROUTER_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID
  formatos/             # presets: tono y ejemplo de guion
  prompts/guion.md      # el prompt del guion
  remotion/             # composicion Reel (React + Remotion 4)
  src/reelgen/
    cli.py  acciones.py  piezas.py  videos.py
    config.py           # pydantic-settings, capas y presets
    modelos.py          # Guion, Frase, Palabra, Revision, Meta
    pipeline.py         # orden de pasos, dependencias, cache por huella, paralelismo
    errores.py  http.py  log.py  costes.py  ffmpeg.py  artefactos.py
    pasos/              # guion voz subtitulos imagenes animacion musica montaje
    providers/          # base.py y llm/ tts/ images/ align/ video/
  assets/musica/  assets/sfx/  assets/fuentes/
  tests/
  legacy/               # scripts originales, solo como referencia
  videos/               # en .gitignore
```

- Cada video vive en `videos/AAAA-MM-DD-HHMM-<slug>/`: `idea.txt`, `guion.json`, `personaje.png`, `voz.mp3`, `palabras.json`, `img_NN.*`, `anim_NN.mp4`, `revision.json`, `media/`, `reel.mp4`, `meta.json` (huellas, origenes, costes) y `log.txt`.
- **Reanudable:** cada paso se salta si su salida ya existe y es valida. Escritura atomica (fichero temporal y luego rename) para no dejar salidas a medias.
- Instalacion global del comando: `uv tool install -e .` o un alias documentado en el README.

## Calidad

- Tests con pytest para la logica pura: validacion del guion, recorte de pausas y tiempos, cortes por frase, referencias de lugar, franja del titular, division de planos largos y reutilizacion de clips.
- `--dry-run` con backends falsos (guion fijo, voz `sine` con tiempos uniformes, imagenes `testsrc2`, clips con zoom de ffmpeg, revision vacia) y el montaje real en Remotion. En los tests, Remotion se sustituye por un mp4 negro salvo en los marcados `integration`.
- Logs legibles por paso. Errores con mensaje accionable ("Falta ELEVENLABS_API_KEY en .env").
- README: instalacion, configuracion de claves, ejemplos de uso y como cambiar la voz o el prompt del guion.

## UX

Prioridad: un video es el montaje de sus piezas (guion, voz, imagenes, musica). Se puede generar, sustituir o congelar cualquiera de ellas y reensamblar con fluidez.

### Origen de cada pieza

- Cada pieza tiene un **origen**: `generado`, `manual` (la aporta el usuario) o `fijado` (generada, pero congelada).
- `manual` y `fijado` se tratan como **entradas**: su huella es su contenido y el pipeline no las regenera ni sobrescribe nunca, aunque cambie lo que las generaria. Los dependientes si se recalculan. Si el fichero de una pieza manual/fijada desaparece, el pipeline falla con un error accionable en vez de regenerarla en silencio.
- Piezas: `guion`, `personaje`, `voz`, `imagen:N` (una por frase) y `musica`. El origen se guarda en `meta.json` del video (`origen`; ausente = `generado`).
- Los ficheros manuales se copian dentro de la carpeta del video y se convierten con ffmpeg: audio a mp3 (`voz.mp3`, `musica.mp3`) e imagenes a PNG recortadas a 9:16 (recorte centrado, sin reescalar) si hace falta.
- Si la voz es manual, sus tiempos los saca el alineador (`[subtitulos] proveedor`).
- La musica manual manda; si no hay, una del catalogo con el animo del guion. Se mezcla a `montaje.vol_musica`.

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

- `rehacer` acepta tambien un paso entero (`guion`, `voz`, `subtitulos`, `imagenes`, `animacion`, `montaje`). Con `imagenes` solo se regeneran las de origen `generado`.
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

Despues vinieron las fases de calidad (ver `PLAN.md`): 0 y 0.5 probaron el flujo nuevo en `scripts/reel2.py`; la 1 lo llevo al pipeline principal y borro el anterior (storyboard, premisas, critico, pulido, edicion, parallax, profundidad, Whisper, plantillas, carteles y ritmo medido).
