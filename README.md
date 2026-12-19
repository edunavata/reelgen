# reelgen

De una idea a un reel vertical con un solo comando: guion (LLM), voz (ElevenLabs), subtitulos palabra a palabra (Whisper en GPU), imagenes (OpenRouter) y montaje (ffmpeg). Cada video es una carpeta de **piezas** que puedes generar, sustituir o congelar. Especificacion en `SPEC.md`; plan en `PLAN.md`.

## Instalacion

```bash
uv sync --extra gpu            # torch cu128 + whisper (Blackwell sm_120); sin --extra gpu no hay Whisper
cp .env.example .env           # OPENROUTER_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID
uv tool install -e ".[gpu]"    # opcional: el comando `reel` en todo el sistema
```

Necesitas `ffmpeg`, y `claude` (Claude Code con sesion iniciada) para el guion por defecto. Prueba sin gastar nada con `reel "idea" --dry-run`.
La voz: la API gratuita de ElevenLabs no admite voces de la libreria (error 402); usa una *premade* en `[voz] voice_id` de `config.toml`.

## Uso

```bash
reel "los pulpos tienen tres corazones"       # todo automatico
reel "idea" --hasta guion                     # parar tras un paso (guion, voz, subtitulos, imagenes, montaje)
reel "idea" --llm openrouter --formato top5   # otro backend de guion / otro preset
reel config                                   # config final y de que capa viene cada valor
```

## Trabajar con las piezas

`[video]` es opcional en todos los comandos: por defecto, el ultimo creado; acepta una ruta o un fragmento del slug (`cielo`).

```bash
reel "por que el cielo es azul" --hasta guion
reel texto                          # narracion lista para pegar (y copiada con wl-copy)
# ... la pegas en la web de ElevenLabs con otra voz y descargas el mp3
reel usar voz ~/Descargas/salva.mp3 # tu voz; se reensambla (imagenes si faltan, subtitulos y montaje)
reel estado                         # pieza, origen, al dia / se rehara, y coste de lo pendiente
reel rehacer imagen:4               # no me gusta la 4
reel fijar imagen:2                 # la 2 me encanta, que no se toque
```

| Comando | Que hace |
|---|---|
| `reel estado [video]` | Tabla de piezas con su origen y estado, y coste estimado de lo pendiente |
| `reel usar [video] voz\|imagen:N\|musica <archivo>` | Mete una pieza tuya (audio a mp3, imagen recortada a 9:16) |
| `reel fijar [video] guion\|voz\|imagen:N` | Congela una pieza generada |
| `reel soltar [video] <pieza>` | Vuelve a origen generado (una pieza manual se regenerara) |
| `reel rehacer [video] <pieza>` | Regenera una pieza o un paso entero; si esta fijada o es manual pide confirmacion |
| `reel texto [video]` | Narracion lista para pegar |
| `reel reanudar [video]` | Reejecuta con cache (sustituye a cualquier script a mano) |
| `reel abrir [video]` | `xdg-open` del `reel.mp4` |

**Origen de una pieza:** `generado`, `manual` (la aportas tu) o `fijado` (generada y congelada). Manual y fijado son *entradas*: el pipeline nunca las regenera ni las sobrescribe, aunque cambie lo que las generaria; sus dependientes si se recalculan. El origen vive en `meta.json` del video.

**Cache:** cada paso se salta si su salida existe y su huella coincide (contenido de las entradas, config relevante y version del paso; nunca fechas). Cambiar la voz rehace voz, subtitulos y montaje, pero no guion ni imagenes; editar el prompt de la escena 5 regenera solo esa imagen.

**Dinero:** antes de una accion que gasta se muestra que se rehara y el coste estimado; en terminal se pide confirmacion si supera `[cli] confirmar_si_coste_usd` (0,20 por defecto). `--si` no pregunta. `[cli] abrir_al_terminar = true` abre el video al acabar.

**Errores:** una linea en rojo y salida 1; `--debug` muestra el traceback.

**Voz manual:** si su transcripcion no coincide con el guion, se avisa y para ese video los subtitulos usan el texto de Whisper (sin correccion ortografica).

## Configuracion

Capas, de menor a mayor: defecto en codigo, `config.toml`, preset `formatos/<formato>.toml`, `videos/<video>/config.toml`, variables `REELGEN_SECCION__CLAVE`, flags. Las claves solo van en `.env`. Cambiar el prompt del guion: `prompts/curiosidad.md` (plantilla Jinja2 con los limites inyectados desde la config).

## Desarrollo

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q
```
Los tests nunca usan proveedores reales (un fixture los desregistra); lo que necesita claves, red o GPU se marca `@pytest.mark.integration`.
