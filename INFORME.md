# Informe

## Qué cambié
- `src/reelgen/pasos/subtitulos.py`: en `PasoSubtitulos.run`, si `al.alinear(...)` lanza `ConfigError` con `"forced_alignment"` en el mensaje, se registra un único aviso (`ctx.log.warning`) y se realiza la alineación con el proveedor `"proporcional"`. Cualquier otro `ConfigError` o `ProviderError` se relanza sin fallback.
- `tests/test_voz.py`: añadidos `test_voz_manual_sin_permiso_usa_proporcional` (con un alineador falso que lanza `ConfigError("sin permiso forced_alignment")`, verificando la alineación proporcional y que el aviso se emite una sola vez) y `test_voz_manual_otros_errores_fallan` (parametrizado con `ConfigError("Falta ELEVENLABS_API_KEY")` y `ProviderError("HTTP 500")`).

## Qué no cambié
- `src/reelgen/providers/align/elevenlabs.py` y `src/reelgen/providers/align/proporcional.py`: ya emitían el `ConfigError` con `"forced_alignment"` y ejecutaban el reparto proporcional respectivamente, por lo que no hizo falta modificarlos.
- `config.toml` y `assets/musica/catalogo.toml`: intactos según las reglas.
- `tests/test_montaje.py::test_props_solo_anima_lo_marcado_y_parte_lo_demas`: fallo preexistente en este worktree (`p["pop"] == None`, fuera del alcance de esta tarea).

## Riesgos
- La detección del error de permiso en `PasoSubtitulos.run` se basa en `"forced_alignment" in str(e)` sobre `ConfigError`. Si en el futuro `ElevenLabsAlineador` cambiara ese texto sin mantener la subcadena `"forced_alignment"`, dejaría de activar el fallback (cubierto en parte por el contrato actual de `ElevenLabsAlineador`).
- Al hacer fallback a `"proporcional"` en caliente manteniendo `subtitulos.proveedor = "elevenlabs"` en config, las siguientes ejecuciones con caché válida reutilizan `palabras.json`; si la voz cambia y se vuelve a ejecutar, volverá a intentar ElevenLabs y a caer en `proporcional` con su aviso.

## Salida de los tests
- `uv run ruff check .`: `All checks passed!`
- `uv run ruff format --check .`: `62 files already formatted`
- `uv run mypy`: `Success: no issues found in 41 source files`
- `uv run pytest -q tests/test_voz.py`: `11 passed in 0.88s`
- `uv run pytest -q`: `1 failed, 107 passed, 1 deselected in 26.74s` (el único fallo es el preexistente `tests/test_montaje.py::test_props_solo_anima_lo_marcado_y_parte_lo_demas` por `p["pop"] == None`).
