# Informe T4: fallback a proporcional si falta `forced_alignment`

## Qué cambié

- `src/reelgen/providers/align/elevenlabs.py`: añadí `SinPermisoForcedAlignment`, que hereda de `ConfigError`. ElevenLabs la lanza solo si el error menciona `forced_alignment` junto con una señal de permiso ausente (`missing`, `permission`, `not permitted` o `not allowed`). Los demás errores HTTP siguen siendo `ProviderError`.
- `src/reelgen/pasos/subtitulos.py`: `PasoSubtitulos.run` captura solo esa excepción, deja un aviso y continúa con el alineador local `proporcional`.
- `tests/conftest.py`: conserva el alineador `proporcional` en el registro de pruebas; es local y no hace llamadas de red.
- `tests/test_voz.py`: cubre la clasificación de errores de ElevenLabs, el fallback con alineador falso, el único aviso, y la propagación de errores ajenos al permiso. Incluye un error que menciona `forced_alignment` sin indicar falta de permiso.

## Qué no cambié

- `src/reelgen/providers/align/proporcional.py` ni la configuración del proveedor.
- `config.toml` ni `assets/musica/catalogo.toml`.
- Los MP3 locales de `assets/sfx/` copiados al worktree para la suite completa están ignorados por Git y no se versionan.
- No hice commits ni usé proveedores reales.

## Riesgos

- La clasificación del permiso depende de que la respuesta de ElevenLabs incluya `forced_alignment` y una señal de permiso ausente. Si la API cambia su redacción, el error seguirá propagándose y quizá no active el fallback.
- El fallback se aplica al ejecutar el paso de subtítulos. Si la voz no cambia y la salida está en caché, el paso se salta como antes.

## Salida de las comprobaciones

- `ruff check --no-cache .`: pasó.
- `ruff format --check --no-cache .`: pasó, 62 archivos formateados.
- `mypy --cache-dir /tmp/mypy-f11-alineador-review`: pasó, 41 archivos fuente.
- `pytest -q tests/test_voz.py`: 13 pasaron.
- Suite completa con un ejecutable `claude` vacío en `PATH` para satisfacer las pruebas que comprueban `shutil.which` (no se ejecutó ni se llamó a ningún proveedor): 110 pasaron, 1 omitido.

## Revisión final

Limita el alineador local al 401 por falta del permiso forced_alignment. Verificación conjunta en la rama f11-integracion.
