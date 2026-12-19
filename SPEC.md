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

### 5. Montaje (ffmpeg)

Parte de `legacy/montaje.py` (zoompan alterno, concat, subtitulos quemados, loudnorm a -14 LUFS, musica opcional) con estas mejoras:

- **Escenas largas:** si una escena supera 3,5 s en pantalla, divide su imagen en 2 planos con distinto zoom o encuadre, para que nunca haya mas de ~3 s sin cambio visual.
- Musica opcional: si existe `assets/musica/*.mp3`, elige una (o la indicada con `--musica`) y la mezcla a volumen bajo.
- Codificacion `libx264 -preset veryfast -crf 20`, con `h264_nvenc` como opcion en config.

## Interfaz

```bash
reel "idea"                       # todo automatico
reel "idea" --revisar             # para tras el guion, abre $EDITOR con guion.json y continua al cerrar
reel "idea" --llm openrouter      # elegir backend de guion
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
  config.toml           # valores por defecto (modelos, voz, duraciones, fuente...)
  .env.example          # OPENROUTER_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID
  prompts/guion.md      # prompt de sistema del guion (iterarlo es parte del juego)
  src/reelgen/
    cli.py  pipeline.py  config.py  modelos.py   # pydantic: Guion, Escena, Palabra
    pasos/guion.py  voz.py  subtitulos.py  imagenes.py  montaje.py
    backends/llm_claude.py  llm_openrouter.py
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

## Fases (un commit por fase)

1. Esqueleto del repo, `pyproject`, config, modelos pydantic y CLI con `--dry-run` de punta a punta (montaje real con entradas falsas).
2. Paso de guion con los dos backends, validacion y reintentos. Probarlo con 3 ideas distintas e iterar el prompt.
3. Voz con ElevenLabs y control de duracion.
4. Whisper y subtitulos con correccion desde el guion.
5. Imagenes en paralelo con reintentos.
6. Mejoras de montaje (division de escenas, musica) y `--revisar`, `--reanudar` y `--rehacer`.
7. Tests, README y un video real generado de principio a fin.
