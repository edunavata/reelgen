# Informe T3: whoosh en cambios de frase

## Qué cambié

- `src/reelgen/config.py`: añadí `montaje.vol_whoosh` con valor por defecto `0.15` y la quité de las claves obsoletas.
- `src/reelgen/pasos/montaje.py`: cuando `montaje.sfx` está activo y existe `assets/sfx/whoosh_1.mp3`, la copia a `media/whoosh.mp3`. Las props pasan la ruta, el volumen y los segundos de cada inicio de frase posterior a la primera. Si el SFX está desactivado o el archivo falta, `whoosh` es `null` y `cambios` queda vacío. Subí la versión del paso de montaje a 10.
- `remotion/src/Reel.tsx` y `remotion/src/Root.tsx`: añadí las props y reproduzco el whoosh con `Sequence`/`Audio` en cada cambio de frase.
- `tests/test_montaje.py`: añadí un test que comprueba la copia del archivo, el volumen, los límites entre frases, la exclusión de cortes internos y la desactivación cuando falta el archivo o `sfx` está apagado.

## Qué no cambié

- No modifiqué `config.toml` ni `assets/musica/catalogo.toml`.
- No usé proveedores reales ni hice llamadas de pago.
- Los MP3 locales se copiaron temporalmente al worktree para que los tests reprodujeran los assets ignorados del checkout principal; no se añadieron al control de versiones.

## Riesgos

- Si `assets/sfx/whoosh_1.mp3` no está presente en una instalación, el montaje continúa sin whoosh por diseño.
- La secuencia reserva un segundo (`ceil(fps)`) para el whoosh, para no cortar el MP3 de unos 0,575 s con FPS de 60.

## Comprobaciones

- `uv run ruff check .`: correcto.
- `uv run ruff format --check .`: 63 archivos ya formateados.
- `uv run mypy`: correcto, 41 archivos fuente.
- `uv run pytest -q`: 106 pasaron, 1 deselected. Se usó un stub local `claude` solo para satisfacer `shutil.which`; los tests mockean la ejecución y no se llamó a ningún proveedor.
- `cd remotion && npx tsc --noEmit -p .`: correcto.

## Revisión final

Añade whoosh por frase e invalida el montaje si cambian los efectos. Verificación conjunta en la rama f11-integracion.
