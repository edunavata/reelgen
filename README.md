# reelgen

De una idea a un reel vertical con un solo comando. El LLM elegido escribe el guion de una pasada y decide qué frases se animan. ElevenLabs pone la voz con los tiempos de cada palabra y las pausas recortadas. Nano Banana 2 (OpenRouter) dibuja una imagen por frase con el mismo personaje y el mismo sitio, y el mismo LLM revisa la hoja de imágenes. Grok Imagine anima solo las frases con una acción concreta. Remotion monta los planos, los subtítulos palabra a palabra, el titular, los golpes y la música. Cada vídeo es una carpeta de **piezas** que puedes generar, sustituir o congelar. La especificación está en `SPEC.md` y el plan en `PLAN.md`.

## Instalación

```bash
uv sync
npm ci --prefix remotion       # Remotion (Node 20+); descarga Chrome headless la primera vez
cp .env.example .env           # OPENROUTER_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID
uv tool install -e .           # opcional: el comando `reel` en todo el sistema
```

Si un `git pull` cambia `pyproject.toml` o `uv.lock`, ejecuta `uv tool install --reinstall -e .`.

Necesitas `ffmpeg`, Node y el proveedor elegido para el guion y la revisión de imágenes. Por defecto se usa Claude Code. Para usar Codex CLI, inicia sesión con ChatGPT mediante `codex login` y compruébala con `codex login status`. Elige `--llm codex` o configura `proveedor = "codex"` en `[guion]`. La opción `modelo_codex` permite fijar un modelo. Vacía, deja que lo elija Codex CLI.

Codex consume cuota de tu sesión. Las imágenes y animaciones siguen usando OpenRouter y la voz usa ElevenLabs. Con `--dry-run` todos los proveedores son falsos, incluso si indicas `--llm`, y el montaje es real.

## Uso

```bash
reel "los pulpos tienen tres corazones"       # todo automático
reel "idea" --hasta guion                     # parar tras un paso: guion, personaje, voz, subtitulos, imagenes, animacion, montaje
reel "idea" --revisar                         # para tras el guion, abre $EDITOR con guion.json y sigue al cerrarlo
reel "por qué los flamencos son rosas" --llm codex --hasta guion
reel reanudar flamencos                       # continúa con los proveedores del vídeo
reel "idea" --llm openrouter --formato top5   # otro backend de guion / otro preset
reel "mi amigo Dani y sus siestas" --formato humor
reel generar gatos                            # idea de una sola palabra (`reel gatos` muestra la ayuda)
reel config                                   # config final y de qué capa viene cada valor
```

## Trabajar con las piezas

`[video]` es opcional en todos los comandos: por defecto es el último creado. Acepta una ruta o un fragmento del slug (`cielo`).

```bash
reel "por que el cielo es azul" --hasta guion
reel texto                          # narración lista para pegar (y copiada con wl-copy)
reel usar voz ~/Descargas/salva.mp3 # tu voz; se alinea con el guion y se remonta
reel estado                         # pieza, origen, al día / se rehará, y coste de lo pendiente
reel costes                         # consumo acumulado del último vídeo
reel rehacer imagen:4               # no me gusta la 4
reel fijar imagen:2                 # la 2 me encanta, que no se toque
```

| Comando | Qué hace |
|---|---|
| `reel lista` | Tabla de vídeos con fecha, título, duración, estado y coste acumulado |
| `reel estado [video]` | Piezas con su origen y estado, y coste estimado de lo pendiente |
| `reel costes [video]` | Consumo de API por vídeo, etapa y escena, con uso de suscripciones, tiempos, reintentos y caché |
| `reel usar [video] voz\|imagen:N\|personaje\|musica <archivo>` | Mete una pieza tuya: el audio se pasa a mp3 y la imagen se recorta a 9:16 (las animadas se rechazan) |
| `reel fijar [video] guion\|personaje\|voz\|imagen:N` | Congela una pieza generada |
| `reel soltar [video] <pieza>` | Vuelve a origen generado (una pieza manual se regenerará) |
| `reel rehacer [video] <pieza>` | Regenera una pieza o un paso (`imagenes`, `animacion`, `subtitulos`, `montaje`); si está fijada o es manual, pide confirmación |
| `reel texto [video]` | Narración lista para pegar |
| `reel reanudar [video]` | Reejecuta con caché |
| `reel abrir [video]` | Abre el `reel.mp4` con `xdg-open` |

**Origen de una pieza:** `generado`, `manual` (la aportas tú) o `fijado` (generada y congelada). Una pieza manual o fijada es una entrada: el pipeline nunca la regenera ni la sobrescribe, pero sus dependientes sí se recalculan. El origen vive en `meta.json`.

**Caché:** un paso se salta si su salida existe y su huella coincide. La huella cubre el contenido de las entradas, la config relevante y la versión del paso, nunca las fechas. Imágenes y clips llevan además una huella por frase. Cambiar la voz rehace voz, subtítulos, animación (si cambia la duración de una frase animada y el clip ya no llega) y montaje. Editar la imagen de la frase 5 regenera solo esa imagen (y su clip si se anima).

Antes de gastar se muestra qué se rehará y el coste estimado. En terminal se pide confirmación por encima de `[cli] confirmar_si_coste_usd` (0,20). Sin terminal y sin `--si`, el comando aborta por encima de `max_coste_sin_tty_usd` (3,0).

Cada vídeo registra sus ejecuciones en `events.jsonl`. `reel costes` muestra el importe comunicado por la API y la estimación según las tarifas configuradas, con `?` donde faltan datos. Ambas cifras pueden corresponder al mismo consumo. Las llamadas compartidas, como el guion y la voz, figuran en su etapa. El uso de Claude y Codex por suscripción se muestra aparte, con la tarifa equivalente si el proveedor la informa. Los vídeos anteriores conservan el saldo de `meta.json`.

**Vídeos antiguos:** las carpetas de la versión anterior (guion por escenas) dan un error claro. Su `reel.mp4` sigue valiendo, pero no se pueden reanudar.

## Cómo se hace un reel

**Guion** (`prompts/guion.md`, una llamada al proveedor seleccionado): 25-35 s, entre 6 y 10 frases y una imagen por frase. El prompt da pocos principios y un ejemplo del formato. El gancho funciona de oído, cada frase empuja a la siguiente y el lenguaje es natural. El final es un remate o un giro, nunca una moraleja explícita. No hay cuotas de palabras: la duración sale de la voz. El tono y el ejemplo vienen del preset (`formatos/curiosidad.toml`, `humor.toml`, `top5.toml`, claves `[guion] tono` y `ejemplo`). Cada frase lleva `texto`, `imagen` (en inglés), `personaje`, `lugar` y `animacion`, que vale `null` o una acción física concreta en inglés. El guion trae además `titular`, `personaje`, `clave` (palabras con golpe) y `musica` (un ánimo del catálogo). Si el JSON no valida, se reintenta con los errores concretos.

**Voz** (`[voz]`): ElevenLabs `/with-timestamps` devuelve el audio y los tiempos de cada letra en la misma llamada. Los silencios de más de `pausa_max_s` (0,2 s) se recortan con `silencedetect` y los tiempos de las palabras se desplazan con ellos. La voz por defecto es la de `[voz] voice_id`. Con una voz tuya (`reel usar voz`), los tiempos salen del *forced alignment* de ElevenLabs. Si ElevenLabs devuelve un 401 por falta del permiso `forced_alignment`, se avisa y se usa el reparto proporcional local, que es aproximado. Los demás errores se propagan.

Si la voz generada supera `[voz] duracion_max_s = 35` tras recortar pausas, `si_excede = "regenerar"` pide un guion más corto una sola vez por vídeo. La estimación incluye ese segundo intento de guion y voz. El ajuste queda en `ajuste_guion.txt`. Si sigue siendo largo, el guion es manual o fijado, o configuras `si_excede = "avisar"`, el proceso continúa con un aviso.

Con `[montaje] sfx = true`, cada cambio de frase reproduce `assets/sfx/whoosh_1.mp3` si está instalado. Ajusta `vol_whoosh` entre 0 y 1 (por defecto 0,15). Cada montaje nuevo guarda también `hoja.png` con un fotograma por segundo. Si falla la hoja, se conserva el vídeo.

**Imágenes** (`[imagenes]`, Nano Banana 2 = `google/gemini-3.1-flash-image`): primero se genera un retrato del protagonista (`personaje.png`). Ese retrato va de referencia en cada frase donde sale el personaje. La imagen anterior del mismo `lugar` también va de referencia, para que el escenario, la luz y el color no cambien entre escenas seguidas. Se generan por oleadas, en paralelo dentro de cada oleada. Los marcos blancos o negros que a veces dibuja el modelo se recortan. Después el proveedor del guion revisa una hoja numerada con todas las imágenes y manda rehacer, una sola vez, las nuevas que tengan anatomía deforme, texto, otro personaje, otro sitio o que no cuenten su frase. Las correcciones quedan en `revision.json`. `[imagenes] revisar = false` la desactiva.

**Animación** (`[animacion]`, `x-ai/grok-imagine-video-1.5-lite` en 720p): solo las frases que el guion marca con una acción. La imagen es el primer fotograma y el clip dura lo que la frase, redondeado hacia arriba (mínimo 2 s). Un clip se reutiliza mientras su imagen y su acción no cambien y siga durando lo bastante. `activa = false` lo desactiva.

**Montaje** (Remotion, `remotion/src/Reel.tsx`, y `loudnorm` a -14 LUFS con ffmpeg):
- Cada frase es un plano. Uno fijo de más de `plano_max_s` (3 s) se parte en cortes de la misma imagen, alternando abierto y cerrado, con Ken Burns suave.
- Los subtítulos van palabra a palabra y no cruzan de una frase a otra.
- El titular sale en la franja que no tapa caras: la que indicó el proveedor al revisar la imagen 1 o, si no hay, la de menos detalle.
- Hay un golpe de zoom con pop en las palabras `clave`.
- La música sale de `assets/musica/` según el ánimo del guion (`catalogo.toml`, opcional). La tuya (`reel usar musica`) manda sobre la del catálogo.

```toml
# assets/musica/catalogo.toml: una tabla por canción; las que no existan se ignoran
["zephiramusic-abstract-lofi-602638.mp3"]
animo = "tranquilo, curioso"
energia = "baja"
```

## Dirección visual procedural

```bash
reel "una historia de calendarios y táperes" --visual local --llm codex
reel "una comedia de hábitos" --visual local --dry-run   # prueba sin proveedores externos
reel "una historia con recursos variados" --visual mixto --llm claude --recursos ./mis-medios
reel rehacer escena:3                                    # vuelve a renderizar ese plano local
```

`--visual local` limita las imágenes y los vídeos a recursos locales y gráficos procedurales. La voz se configura por separado. `--visual mixto` permite combinar recursos locales y generativos dentro de la estimación `[guion] presupuesto_visual_usd`. `clasico` mantiene el flujo por defecto. Los presets y la reanudación conservan la opción por vídeo.

En `guion.json`, cada frase puede llevar un objeto `visual` con estrategia, paleta y capas. Un plano híbrido admite tanto un fondo como un medio insertado, ambos con rutas relativas a la carpeta del vídeo. Usa `--recursos` al crear el vídeo o guarda los archivos en `recursos/` dentro de una carpeta existente. Las capas siguen el tiempo de la frase y pueden combinar gráficos 2D con un escenario 3D. El montaje añade subtítulos, música y efectos sobre el plano compuesto. El [catálogo de instrucciones](prompts/visual.md) contiene los parámetros de cada componente.

Las escenas con plan visual se guardan en `escenas/` y se reutilizan por contenido, duración, configuración y versión de sus componentes. Las escenas anteriores siguen usando sus piezas de imagen y animación. `events.jsonl` registra el tiempo local, la estrategia y las versiones usadas por escena.

Los comandos, resultados comparativos y MP4 de demostración se documentan en [ROADMAP_VISUAL.md](ROADMAP_VISUAL.md).

## Configuración

Las capas, de menor a mayor: defecto en código, `config.toml`, preset `formatos/<formato>.toml`, `videos/<video>/config.toml`, variables `REELGEN_SECCION__CLAVE` y flags. Las claves de API solo van en `.env`. Las claves de versiones anteriores (`[parallax]`, `[edicion]`, `guion.premisas`...) se ignoran con un aviso; cualquier otra clave desconocida es un error.

## Desarrollo

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q
uv run pytest -q -m integration   # incluye el render real con Remotion
```

Los tests nunca usan proveedores reales: un fixture los desregistra. En los tests normales, Remotion se sustituye por un mp4 negro.
