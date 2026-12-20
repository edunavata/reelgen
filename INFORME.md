# Informe T1: límite de duración de la voz

## Qué se cambió

- `src/reelgen/config.py`: añadidos `voz.duracion_max_s` (35 s) y `voz.si_excede` (`regenerar` o `avisar`, por defecto `regenerar`). Las claves ya no se tratan como obsoletas.
- `src/reelgen/pasos/voz.py`: se mide `voz.mp3` después de recortar pausas. Si supera el límite, se escribe `ajuste_guion.txt` y se pide una única regeneración cuando el guion es generado y `si_excede = "regenerar"`. En los demás casos se registra un aviso. El límite y la política entran en la huella de voz; versión del paso subida a 5.
- `src/reelgen/pasos/guion.py`: incorpora el contenido de `ajuste_guion.txt` al mensaje de usuario y a la huella del paso.
- `src/reelgen/pipeline.py`: captura la solicitud de regeneración y vuelve a ejecutar los pasos una vez. Si la segunda voz sigue superando el máximo, continúa y registra el aviso.
- Tests: cubren configuración, mensaje y huella del ajuste, una sola regeneración, acortado exitoso, modo `avisar`, guion manual/fijado y medición posterior al recorte de pausas.

## Qué no se cambió

- No se tocaron `config.toml` ni `assets/musica/catalogo.toml`.
- No se usaron proveedores reales ni se hicieron llamadas de pago. Los tests usan el LLM y TTS falsos.
- No se hizo commit.

## Riesgos

- Si el LLM no acorta lo suficiente en el único reintento, el pipeline continúa con la voz larga y muestra un aviso.
- `ajuste_guion.txt` permanece en la carpeta del vídeo para que forme parte de la huella y del mensaje del guion en ejecuciones posteriores; se puede quitar para retirar esa instrucción.

## Comprobaciones

Ejecutadas con el entorno ya instalado mediante `uv run --no-sync` para evitar sincronizar dependencias de red en el worktree:

- `ruff check --no-cache .`: `All checks passed!`
- `ruff format --check --no-cache .`: `62 files already formatted`
- `mypy --cache-dir /tmp/mypy_f11_duracion`: `Success: no issues found in 41 source files`
- `pytest -q -o cache_dir=/tmp/pytest_f11_duracion`: `113 passed, 1 deselected in 29.24s`
- Tests focales (`tests/test_voz.py tests/test_guion.py tests/test_config.py`): `37 passed in 4.83s`

## Revisión final

Acorta el guion una vez antes de generar imágenes y estima ambos intentos. Verificación conjunta en la rama f11-integracion.
