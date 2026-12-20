# Plan reelgen v2 (SPEC con arquitectura): 7 fases, un commit por fase

**ESTADO: COMPLETADO.** Fases 1-5 como estaban; 6 y 7 absorbidas en las iteraciones de UX y "mas adictivos": division de escenas en planos (`plano_max_s`), musica con ducking y fundidos, efectos de sonido, preset `top5`, `--hasta`/`reanudar`/`rehacer`, `reel lista`, tests (pytest + marcados integration) y README completo. Un reel real generado de punta a punta.

## Fase 1 de calidad: el flujo de reel2 en el pipeline (hecha, 20 de diciembre de 2026)

Las fases 0 y 0.5 (`scripts/reel2.py`, rama `fase0-calidad`) probaron el flujo nuevo en dos reels. La fase 1 lo lleva a `reel` y borra lo anterior.

- **Pasos:** guion, personaje, voz, subtitulos, imagenes (con revision), animacion y montaje. Fuera: storyboard, premisas, critico, pulido, edicion, profundidad y parallax (`render.py`), Whisper, plantillas de Pillow, carteles ASS, ritmo medido (`estado.json`) y limites de palabras y escenas. Fuera tambien el extra `gpu` y el indice de torch.
- **Se mantiene:** caché por huella (ahora tambien por clip), fijar/soltar/rehacer/usar, `--revisar` (solo `guion.json`), config por capas, costes, CLI y catalogo de musica.
- **Arreglos sobre la 0.5:**
  - Solo se animan las frases que Opus marca con una accion concreta. Las demas usan cortes de la misma imagen (abierto/cerrado) con Ken Burns, aunque duren mas de 3 s.
  - El titular nunca tapa la cara: va en la franja que dice Opus al revisar la imagen 1 o, si no hay, en la de menos detalle. Los clasificadores Haar no vienen en opencv 5, asi que no hay deteccion local de caras.
  - Prompt del guion: el final es un remate o giro, nunca una moraleja explicita.
  - Coherencia de escenario y color: cada frase lleva un `lugar`; la imagen anterior del mismo lugar va de referencia, y se genera por oleadas.
- **Voz manual:** forced alignment de ElevenLabs. La clave actual no tiene el permiso `forced_alignment` (HTTP 401, comprobado), asi que el error lo dice y propone `[subtitulos] proveedor = "proporcional"`.
- **Config:** las claves antiguas (`[parallax]`, `guion.premisas`...) se ignoran con un aviso; las demas desconocidas siguen siendo error.
- **Videos antiguos:** error claro; no se pueden reanudar.
- **Prueba final:** "por qué se contagian los bostezos": 37,8 s, 8 frases, 4 animadas, 2 imagenes rehechas por la revision (texto en una alfombra). Coste 1,47 USD (imagenes 0,68 + retrato 0,07, clips 0,67, voz 0,05; guion y revision por la suscripcion). Pendiente: el guion se paso de largo (123 palabras para 70-95).

Paro al final de cada fase para que pruebes. No toco nada hasta tu OK.

## Fases
1. [x] Base: pyproject (uv, cu128), ruff, mypy estricto, pre-commit, config por capas (pydantic-settings), modelos, Protocols + registro, pipeline con huellas, CLI typer, `--dry-run` completo con fakes y montaje real portado de legacy. Incluye `errores.py`, `http.py` (httpx), `log.py` (rich), `costes.py`, `reel config`, `--formato` con un preset `curiosidad.toml`. CI en GitHub Actions.
2. [x] Guion: `llm/claude_cli.py` y `llm/openrouter.py`, plantilla Jinja2 con reglas inyectadas desde config, hash del prompt en meta, validación + 2 reintentos con errores concretos. Pruebo con 3 ideas.
3. [x] Voz: `tts/elevenlabs.py`, ffprobe, `atempo` hasta 1,15x, interfaz lista para timestamps.
4. [x] `transcribe/whisper.py` (turbo, CUDA), `palabras.json`, `subs.ass`, corrección con `difflib`.
5. [x] `images/openrouter.py`: 4 en paralelo, huella por escena, backoff en 429/5xx.
6. [x] Montaje: división de escenas >3,5 s, música, nvenc, `--revisar`, `--reanudar`, `--rehacer`, presets `top5` e `historia`.
7. [x] Tests pytest + integration marcados, README, un vídeo real.

## Decisiones propias
- La fase 1 es la grande: aquí invierto el tiempo, como pide la spec.
- Dependencias a añadir: typer, pydantic-settings, httpx, rich, jinja2, soundfile.
- Pipeline: ejecución en paralelo con hilos (no asyncio); Protocols síncronos.
- Huella = sha256 de entradas + config relevante + hash de prompt, en `meta.json`.
- Legacy intacto, solo referencia.

## Fase parallax por plano (hecha, diciembre de 2026)
- Paso `profundidad` (pieza `profundidad`, huella por escena en `meta.profundidad`): Depth Anything V2 small en GPU (extra `gpu`: torch + transformers, preprocesado con OpenCV, sin Pillow), `fake` con degradado vertical para `--dry-run`. Corre en paralelo con voz y subtitulos (solo depende de las imagenes).
- Motor propio `render.py`: `warpAffine`/`remap` bilineal, subpixel. Sustituye a zoompan en todos los movimientos. El golpe de zoom pasa a `perspective` (interpola subpixel) en la pasada final.
- Clips por plano en `clips/<huella>.mp4` (libx264 crf 12, mismos codec, tamano, fps, pix_fmt y timebase), concat demuxer sin recodificar y pasada final con golpes, subtitulos y audio. Se comprueba que cada clip tiene exactamente los fotogramas del plano.
- `tests/movimiento.py` mide ahora con flujo optico (Lucas-Kanade + semejanza): la correlacion de fase sesgaba los movimientos subpixel hacia el pixel entero. `test_saltos` exige 3,3 veces menos salto que antes y velocidad constante en los paneos, en los dos modos.

## Fase narrativa libre y recursos (hecha, diciembre de 2026)
- Storyboard por objetivos (gancho, arco emocional, variedad, remate) y no por cuotas; ficha solo de identidad; `animo` por escena traducido en expresion, postura, luz y color; planos sin personaje permitidos; "no text" reforzado en cada prompt.
- Backend y modelo por etapa (storyboard, guion, critico) en `[guion]`, sin cambiar huellas antiguas. Critico con enganche y variedad.
- Carteles por palabra (ASS en la pasada final, `.final.ass`) con subtitulos discretos; plantillas `lista_escrita`, `tachado` y `contador` (`plantillas.py`) renderizadas como clips.

## Dudas nuevas y pendientes
- `--reanudar` y `--rehacer` ahora son casi redundantes con la caché por huella. Propongo mantenerlos como atajos: `--rehacer` borra huellas, `--reanudar` solo reejecuta.
- Capa "preset de formato" va tras `config.toml` y antes de overrides por vídeo: ¿`--formato` se guarda en el `config.toml` del vídeo para reanudar igual? Propongo que sí.
- Los presets `top5` e `historia` piden prompts distintos: ¿los escribo en fase 6 o solo `curiosidad` y los demás los añades tú? Propongo solo `curiosidad` más un `top5` mínimo.
- mypy o pyright: elijo mypy estricto salvo que prefieras pyright.
- Whisper/torch no tienen tipos: `ignore_missing_imports` para esos módulos.
- Pendientes de antes: `aviso` opcional; escena 0 validada con límite del gancho (legacy tiene 15 palabras); total 85-100 palabras como error duro; fuente DejaVu por defecto; `--rehacer imagen:5` solo remonta.
- Git: ¿commits en `master` (la principal es `main`)? ¿Hago repo de GitHub y CI, o solo el YAML?
- Música: ¿pones tú los mp3 en `assets/musica/`?

## Decisiones aprobadas
- La huella de cada paso incluye una constante `VERSION` del paso y se calcula sobre el contenido de los artefactos, nunca sobre mtime.
- `--reanudar` y `--rehacer` son atajos: `--rehacer <paso>` invalida la huella de ese paso; los dependientes caen por la caché.
- `--formato` y los overrides de CLI que afecten al resultado se guardan en el `config.toml` del vídeo.
- Presets: `curiosidad` en fase 1, `top5` mínimo en fase 6. `historia` lo hace el usuario.
- mypy estricto; `ignore_missing_imports` solo para whisper.
- `aviso`, `descripcion`, `hashtags` opcionales. Escena 0 máx. 12 palabras, resto 5-12. Total de palabras error duro, límites en config.
- Con `aviso`: en TTY pregunta; no interactivo para por defecto (configurable).
- Rama `main`. No se crea repo en GitHub; solo el YAML de CI.
- Música: la aporta el usuario después; todo funciona sin ella.
- Fase 1 puede tener varios commits; parada al final de la fase.

## Cambio de plan en la fase 4 (aprobado tras la fase 1)
- torch y openai-whisper pasan a un grupo opcional `gpu` (extra instalable con `uv tool install -e ".[gpu]"` / `uv sync --extra gpu`).
- `import whisper` diferido, dentro de `providers/transcribe/whisper.py`; sin el grupo, error accionable ("instala el extra gpu").
- CI sin ese grupo: `uv sync --locked` sin extra, solo `--dry-run` y tests.
- typer fijado a `>=0.29,<0.30` porque `GrupoPorDefecto` usa API interna del click vendorizado.
