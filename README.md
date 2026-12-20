# reelgen

De una idea a un reel vertical con un solo comando: guion (LLM), voz (ElevenLabs), subtitulos palabra a palabra (Whisper en GPU), imagenes (OpenRouter), profundidad (Depth Anything en GPU) y montaje con parallax (motor propio con OpenCV + ffmpeg). Cada video es una carpeta de **piezas** que puedes generar, sustituir o congelar. Especificacion en `SPEC.md`; plan en `PLAN.md`.

## Instalacion

```bash
uv sync --extra gpu            # torch cu128 + whisper + transformers (Blackwell sm_120); sin --extra gpu no hay Whisper ni parallax
cp .env.example .env           # OPENROUTER_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID
uv tool install -e ".[gpu]"    # opcional: el comando `reel` en todo el sistema
```

**Tras anadir o actualizar dependencias** (un `git pull` que cambie `pyproject.toml`/`uv.lock`), reinstala el comando global o seguira con las viejas (por ejemplo, sin OpenCV ni transformers):

```bash
uv tool install --reinstall -e ".[gpu]"
```

Necesitas `ffmpeg`, y `claude` (Claude Code con sesion iniciada) para el guion por defecto. Prueba sin gastar nada con `reel "idea" --dry-run`.
La voz: la API gratuita de ElevenLabs no admite voces de la libreria (error 402); usa una *premade* en `[voz] voice_id` de `config.toml`.

## Uso

```bash
reel "los pulpos tienen tres corazones"       # todo automatico
reel "idea" --hasta guion                     # parar tras un paso (storyboard, guion, personaje, voz, subtitulos, edicion, imagenes, profundidad, montaje)
reel "idea" --revisar                         # para tras el guion, abre $EDITOR con guion.json y sigue al cerrarlo
reel "idea" --llm openrouter --formato top5   # otro backend de guion / otro preset
reel "mi amigo Dani y sus siestas" --formato humor   # satira y vacile entre amigos
reel generar gatos                            # idea de una sola palabra (`reel gatos` muestra la ayuda)
reel help [subcomando]                        # ayuda; un subcomando desconocido tambien la muestra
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
| `reel lista` | Tabla de videos: fecha, titulo, duracion, estado (completo / pendiente) y coste acumulado |
| `reel estado [video]` | Tabla de piezas con su origen y estado, y coste estimado de lo pendiente |
| `reel usar [video] voz\|imagen:N\|personaje\|musica\|edicion <archivo>` | Mete una pieza tuya (audio a mp3, imagen fija recortada a 9:16 (las animadas se rechazan), edicion.json validado) |
| `reel fijar [video] storyboard\|guion\|personaje\|voz\|edicion\|imagen:N` | Congela una pieza generada |
| `reel soltar [video] <pieza>` | Vuelve a origen generado (una pieza manual se regenerara) |
| `reel rehacer [video] <pieza>` | Regenera una pieza o un paso entero; si esta fijada o es manual pide confirmacion |
| `reel texto [video]` | Narracion lista para pegar |
| `reel reanudar [video]` | Reejecuta con cache (sustituye a cualquier script a mano) |
| `reel abrir [video]` | `xdg-open` del `reel.mp4` |

**Origen de una pieza:** `generado`, `manual` (la aportas tu) o `fijado` (generada y congelada). Manual y fijado son *entradas*: el pipeline nunca las regenera ni las sobrescribe, aunque cambie lo que las generaria; sus dependientes si se recalculan. El origen vive en `meta.json` del video.

**Cache:** cada paso se salta si su salida existe y su huella coincide (contenido de las entradas, config relevante y version del paso; nunca fechas). Cambiar la voz rehace voz, subtitulos y montaje, pero no guion ni imagenes; editar el prompt de la escena 5 regenera solo esa imagen.

**Dinero:** sin terminal (cron, scripts) y sin `--si`, si el coste estimado supera `[cli] max_coste_sin_tty_usd` (1,0) el comando aborta. Antes de una accion que gasta se muestra que se rehara y el coste estimado; en terminal se pide confirmacion si supera `[cli] confirmar_si_coste_usd` (0,20 por defecto). `--si` no pregunta. `[cli] abrir_al_terminar = true` abre el video al acabar.

**Errores:** una linea en rojo y salida 1; `--debug` muestra el traceback.

**Palabras fantasma:** las palabras que Whisper se inventa en el silencio del final del audio (detectado con `silencedetect`) o que no se parecen a ninguna del guion se descartan antes de alinear.

**Voz manual:** si su transcripcion no coincide con el guion, se avisa y para ese video los subtitulos usan el texto de Whisper (sin correccion ortografica).

## Hecho para enganchar

**Guion** (`prompts/curiosidad.md`, preset `top5` para cuenta atras 5 a 1, preset `humor` con `prompts/humor.md`: satira y vacile entre amigos, datos inventados exagerados hasta el absurdo (nunca con pinta de estadistica real), sin `aviso`, contado con toda seriedad en el registro que mejor le siente a la idea (anuncio, documental, diario, tutorial, telenovela...: cada premisa propone el suyo) para que contraste con lo que cuenta y cierre en bucle): 25-30 s (`[guion] duracion_min_s/max_s`), `titular` de 2-5 palabras, 1-2 palabras de `enfasis` por escena (literales del texto, se validan) y un re-enganche obligatorio hacia la mitad (`reenganche`). Los limites de palabras salen de la duracion y del **ritmo medido** de tu voz: cada vez que se genera voz se guardan las palabras/s por `voice_id` en `estado.json` (local, fuera de git); con voz manual, por video. El paso guion usa el valor medido si existe.

**Storyboard** (`storyboard.json`, pieza propia: `estado`, `fijar`, `rehacer`): antes de escribir las frases, el LLM elige la premisa y planifica la historia (`prompts/storyboard.md`). El prompt pide objetivos, no cuotas: gancho en los 2 primeros segundos, un arco emocional claro, variedad visual entre escenas seguidas, un remate y nada forzado. La ficha visual fija solo la **identidad** del personaje (cara, pelo, complexion, algun rasgo); la ropa, la pose, la expresion y el lugar los decide cada escena. Cada escena lleva un **estado de animo** (`animo`: ilusion, culpa, alivio...), que el prompt de imagen traduce en expresion, postura, luz y color; puede no mostrar al personaje (planos simbolicos o de detalle: la zapatilla abandonada, la nevera abierta a las dos de la manana). Escenarios: los que necesite la historia, reutilizados cuando dan continuidad. Por escena: que pasa, que se ve, escenario, plano, camara (`push_in`, `pull_out`, `pan_lateral`, `estatico`) con su motivo, si lleva parallax y, opcionales, carteles y animacion (abajo); camara, parallax y recursos son herramientas, no cuotas. El guion se escribe a partir de el (una escena por plan) y la camara de cada escena sale de el (el editor sigue eligiendo intensidad, efectos y musica). `--revisar` lo muestra y abre `guion.json` y `storyboard.json`: si solo editas el storyboard, el guion se reescribe desde el. Los videos anteriores al storyboard siguen como estaban (`reel rehacer storyboard` se lo crea).

**Coherencia visual:** cada prompt de imagen lleva la ficha del personaje y del escenario, identica en todas las escenas, el plano, el animo y un "no text" reforzado (calendarios, pantallas y carteles en blanco); con parallax pide composicion con primer plano, plano medio y fondo. Primero se genera un retrato del personaje (`personaje.png`, pieza propia, `reel usar personaje <archivo>` para poner el tuyo), que se manda como imagen de referencia en cada escena donde sale; si un escenario se repite, la primera imagen de ese escenario tambien va de referencia.

**Guion en etapas** (`[guion]`): primero `premisas = 8` angulos distintos para la idea y se elige el mas fuerte con su motivo (`premisas.json`); luego `candidatos = 3` guiones para esa premisa, que un critico (otra llamada al LLM, `prompts/critico.md`) puntua en gancho, enganche, sorpresa, variedad (castiga lo repetido y lo forzado), ritmo, remate y coherencia (la historia se sigue sin saltos, la ficha se respeta y cada prompt cuenta lo que dice su frase); se queda el mejor y los demas, con sus notas, van a `candidatos.json`; por ultimo `pulido = true` quita relleno y afila el remate sin cambiar escenas, re-enganche ni imagenes (`prompts/pulido.md`); el critico puntua la version pulida frente a la anterior y, si baja la coherencia, se queda la anterior. Si una etapa falla se sigue sin ella; si ningun candidato cumple las reglas, un solo intento como antes. `premisas = 0`, `candidatos = 1`, `pulido = false` es el guion de una sola llamada. Los prompts piden escribir para el oido: frases cortas, comas donde se respira, puntos suspensivos para las pausas dramaticas, sin parentesis ni incisos (se valida).

**Modelo por etapa** (`[guion]`): storyboard (con las premisas), guion (candidatos y pulido) y critico pueden usar backend y modelo distintos. Por defecto, todos los del guion (`proveedor`, `modelo`/`modelo_openrouter`):

```toml
[guion]
proveedor_storyboard = "claude_cli"   # o "openrouter"; "" = el del guion
modelo_storyboard = "opus"            # alias de `claude -p` o id de OpenRouter
proveedor_critico = "openrouter"
modelo_critico = "anthropic/claude-opus-5.5"
```

Ejemplo listo para copiar, con Opus por suscripcion en las tres etapas: `config.opus.ejemplo.toml`. `claude_cli` (alias de `claude`) llama a Claude Code en modo headless (`claude -p --output-format json --model <modelo> --tools ""`), con la suscripcion. Si falla o se agota el limite, el paso para con un error claro: nunca se pasa a OpenRouter sin avisar. Con OpenRouter el coste es el que devuelve su `usage.cost` (si no viene, se estima con `[precios]`). Cambiar estos modelos no rehace guiones ya hechos salvo el del critico, que si entra en la huella del guion.

**Carteles** (`[carteles]`): el storyboard puede marcar en una escena 0-2 palabras o datos clave (`"30 PAGINAS"`, `"6:00"`) anclados a una palabra que la frase dice literalmente (se valida en el guion y el pulido la conserva); como mucho `max_por_reel = 4` (validado). Se dibujan en la pasada final: fondo oscuro redondeado, texto amarillo en negrita, entran creciendo con un pequeno rebote justo cuando la voz dice la palabra y se desvanecen (`duracion_s`, `fuente`, `tamano`, `color_texto`, `color_fondo`, `opacidad_fondo`, `radio`, `relleno`, `posicion_y`). Mientras hay uno, los subtitulos se reducen (`subtitulos = "reducir"`, a `escala_subtitulos = 0.7` y mas tenues), se ocultan (`"ocultar"`) o siguen igual (`"normal"`).

**Animaciones** (`plantillas/`, Pillow + el motor de clips): una escena puede dibujarse con codigo en vez de con una imagen (como mucho 2 por reel; no se genera su imagen ni su mapa de profundidad). `lista_escrita`: las lineas se escriben a mano en una libreta, con un lapiz que sigue la escritura y cada linea cuando la voz la dice (el fondo `plantillas/libreta/fondo.png` se genero una vez y se reutiliza; el rectangulo de la hoja esta en `plantillas/libreta/pagina.json`; fuente manuscrita Caveat, OFL). `tachado`: la lista ya escrita y cada elemento se tacha cuando suena. `contador`: un numero que sube de `desde` a `hasta` con su `etiqueta`. Carteles y animaciones son opcionales: el storyboard los usa solo cuando cuentan algo mejor que una imagen.

**Voz** (`[voz]`): `modelo = "eleven_multilingual_v2"` por defecto, sin etiquetas de emocion; `"eleven_v3"` es la alternativa (el guion anade una `emocion` por escena, `[excited]`, `[sarcastic]`..., que va delante del texto), pero en textos largos sonaba robotica y metalica. Cada escena se manda acabada en punto, interrogacion o exclamacion y separada de la siguiente con una pausa real: `<break time="0.4s"/>` en v2 (`pausa_s`), parrafo aparte en v3 (no admite `<break>`). `voice_settings`: `stability = 0.5`, `similarity_boost = 0.75`, `style = 0.3`, `use_speaker_boost = true`, `speed = 1.0`. El texto enviado y estos ajustes entran en la huella de la voz.

**Edicion** (paso `edicion`, entre subtitulos y montaje; pieza `edicion.json`): decide el movimiento de camara de cada escena (`zoom_in`, `zoom_out`, `pan_izq`, `pan_der`, `pan_arriba`, `fijo`; `suave` o `media`) y los pocos efectos que marcan la estructura (gancho, re-enganche, revelacion, cierre). Los eventos (`golpe_zoom`, `pop`, `whoosh`, `transicion`) se anclan a un **indice de palabra** de `palabras.json` y llevan un `motivo` obligatorio (util para depurar). Lo hace un LLM propio (`[edicion] proveedor`/`modelo`, por defecto `claude`/`sonnet`, independiente de `[guion]`; prompt en `prompts/edicion.md`), con presupuestos duros validados en codigo: `golpe_zoom_max = 3`, `pop_max = 3`, `whoosh_max = 4`, `transicion_max = 1`, `separacion_min_s = 3.0` entre eventos, nada en los primeros `inicio_libre_s = 0.5`, y como mucho un momento con golpe de zoom y pop juntos (el climax); el whoosh solo en cambios de escena y la transicion en el re-enganche. Si no cumple, se reintenta 2 veces con los errores concretos; si sigue fallando, se usan las reglas sobrias con un aviso (el video no se bloquea). `[edicion] modo = "sobrio"` salta el LLM y usa solo las reglas: camara que no repite movimiento, re-enganche y pocos efectos repartidos. `reel usar edicion fichero.json` (se valida), `fijar`, `soltar` y `rehacer edicion` funcionan como con cualquier pieza. Su huella depende del texto del guion, de `palabras.json`, de la config de edicion y del hash del prompt.

**Profundidad** (paso `profundidad`, pieza `profundidad`): un mapa `profundidad_NN.png` por imagen (gris de 16 bits, blanco = cerca) con Depth Anything V2 small en GPU (`[profundidad] proveedor = "depth_anything"`, el modelo se descarga de Hugging Face la primera vez). Huella por escena: cambiar una imagen recalcula solo su mapa. Se puede `fijar`, `soltar` y `rehacer profundidad`; para retocar un mapa, sustituye su png y fijala.

**Movimiento** (`[montaje] movimiento`): `"parallax"` (por defecto) desplaza cada pixel segun su profundidad: el primer plano se mueve mas que el fondo en paneos y zooms. `[parallax] amplitud = 0.03` (fraccion del ancho; sobreescala la imagen lo justo para no ver bordes), `suavizado = 0.008` (dilata y difumina el mapa en los contornos para que no se desgarren) y `umbral_uniforme = 0.15` (un mapa que varia menos va sin parallax). En los planos con parallax, `desenfoque = 0.005` desenfoca el fondo segun la profundidad con el foco en el primer plano y `vineta = 0.25` oscurece suavemente los bordes (0 los desactiva). Solo llevan parallax las escenas que el storyboard marca. `"plano"` no calcula mapas ni necesita GPU. El render es propio (OpenCV, subpixel, un clip por plano en `clips/` cacheado por su huella); la pasada final de ffmpeg anade golpes de zoom, subtitulos y audio.

**Montaje** (`[montaje]`): ningun plano dura mas de `plano_max_s` (3,0); las escenas largas se parten en planos y el movimiento es continuo (el segundo plano sigue el mismo recorrido con el mismo encuadre, sin saltos ni sonido); `zoom` base 0,06; golpe de zoom (`punch_s` 0,4 s con entrada y salida suaves, `punch_zoom` +4 %) solo en los eventos `golpe_zoom`; titular grande centrado ~1,5 s (`titular`); barra de progreso fina abajo (`barra_progreso`, `barra_altura`).

**Subtitulos** (`[subtitulos]`): palabra que suena en `color_activo`; las de enfasis en `color_enfasis` (naranja) y `escala_enfasis` (125 %) cuando suenan.

**Sonido:** `assets/musica/` (mp3/wav/ogg/m4a/flac): la tuya con `reel usar musica` manda sobre todo; si no, con `assets/musica/catalogo.toml` (opcional) el paso edicion elige la cancion segun el tono del guion y guarda su motivo en `edicion.json` (`reel estado` lo muestra); sin catalogo, o si la elegida ya no esta en el, una al azar con la semilla del video. `[edicion] animo_preferido` (el preset `humor` pone `"humor"`): si el catalogo tiene canciones con ese `animo`, se elige solo entre ellas (tambien al azar); si no tiene ninguna, entre todas. Formato del catalogo, una tabla por cancion (las que no existan en la carpeta se ignoran; cambiarlo rehace la edicion):

```toml
["zephiramusic-abstract-lofi-602638.mp3"]
animo = "tranquilo, curioso"
energia = "baja"
```

Musica con ducking real con `sidechaincompress` bajo la voz, fundido de entrada y salida. `assets/sfx/`: `whoosh_*`, `pop_*` y `transicion_*` suenan solo en los eventos de la edicion (una `transicion` sin ficheros `transicion_*` suena como whoosh), a volumenes bajos por defecto (`vol_*`). Toda la mezcla (voz, musica y efectos) pasa por un limitador final a `techo_db = -1.0` dBTP (con 0,3 dB de margen para el aac). Carpetas vacias: funciona igual, sin musica o sin efectos. Todo se activa/desactiva por config (`musica`, `ducking`, `sfx`, `punch`...) y entra en las huellas del montaje (cambiar un fichero de `assets/` rehace solo el montaje).

## Configuracion

Capas, de menor a mayor: defecto en codigo, `config.toml`, preset `formatos/<formato>.toml`, `videos/<video>/config.toml`, variables `REELGEN_SECCION__CLAVE`, flags. Las claves solo van en `.env`. Cambiar el prompt del guion: `prompts/curiosidad.md` (plantilla Jinja2 con los limites inyectados desde la config).

## Desarrollo

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q
```
Los tests nunca usan proveedores reales (un fixture los desregistra); lo que necesita claves, red o GPU se marca `@pytest.mark.integration`.
