Trabajas en un worktree de reelgen (CLI Python que hace reels; lee README.md y la sección "Fase 1 de calidad" de PLAN.md antes de tocar nada).
Reglas:
- Cambio mínimo que resuelva la tarea; sigue el estilo del código (español, sin tildes en identificadores, comentarios de una línea solo para el porqué).
- No toques config.toml ni assets/musica/catalogo.toml. Sin llamadas de pago: nada de proveedores reales, solo tests y `uv run reel "idea" --dry-run`.
- Antes de terminar: `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q` deben pasar.
- NO hagas commit (lo hace el script). Escribe INFORME.md en la raíz: qué cambiaste, qué no, riesgos, salida de los tests.

Tarea:
