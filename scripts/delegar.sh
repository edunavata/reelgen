#!/usr/bin/env bash
# Lanza las tareas de scripts/delegados/ en worktrees propios con codex/agy headless.
# Revisar: logs/delegados/RESUMEN.md, INFORME.md y `git diff fase0-calidad...f11-x`.
# Descartar: git worktree remove ../reelgen-wt/f11-x && git branch -D f11-x
set -uo pipefail
RAIZ=$(git rev-parse --show-toplevel); cd "$RAIZ"
BASE=${BASE:-fase0-calidad}; WT=${WT:-$RAIZ/../reelgen-wt}; LOGS=$RAIZ/logs/delegados
CODEX_MODEL=${CODEX_MODEL:-}; AGY_MODEL=${AGY_MODEL:-}  # vacio = modelo por defecto de cada CLI
mkdir -p "$WT" "$LOGS"
# tarea|rama|agente|esfuerzo
TAREAS=("T1-duracion|f11-duracion|codex|high" "T2-hoja|f11-hoja|agy|medium"
        "T3-sfx|f11-sfx|codex|medium" "T4-alineador|f11-alineador|agy|medium")

lanzar() {
  IFS='|' read -r t rama agente esfuerzo <<<"$1"
  local d=$WT/$rama log=$LOGS/$rama.log
  git worktree add -q -b "$rama" "$d" "$BASE" || { echo "worktree $rama ya existe" >"$log"; return 1; }
  ln -s "$RAIZ/remotion/node_modules" "$d/remotion/node_modules"
  (cd "$d" && uv sync -q) >>"$log" 2>&1
  local prompt; prompt="$(cat scripts/delegados/comun.md scripts/delegados/$t.md)"
  if [ "$agente" = codex ]; then
    codex exec -C "$d" -s workspace-write ${CODEX_MODEL:+-m "$CODEX_MODEL"} \
      -c model_reasoning_effort="$esfuerzo" -o "$d/RESPUESTA.md" "$prompt" >>"$log" 2>&1
  else
    (cd "$d" && agy -p "$prompt" ${AGY_MODEL:+--model "$AGY_MODEL"} --effort "$esfuerzo" \
      --mode auto --dangerously-skip-permissions --print-timeout 60m) >>"$log" 2>&1
  fi
  echo "salida agente: $?" >>"$log"
  # el script verifica y hace el commit (el agente no)
  (cd "$d" && rm -f remotion/node_modules && uv run ruff check . && uv run ruff format --check . \
    && uv run mypy && uv run pytest -q) >"$LOGS/$rama.checks" 2>&1; echo "checks: $?" >>"$LOGS/$rama.checks"
  (cd "$d" && git add -A && git commit -qm "wip($rama): tarea delegada a $agente, pendiente de revision" ) >>"$log" 2>&1
}

for x in "${TAREAS[@]}"; do lanzar "$x" & done; wait

{ echo "# Resumen delegados $(date '+%F %R')"
  for x in "${TAREAS[@]}"; do IFS='|' read -r t rama agente _ <<<"$x"
    echo "## $rama ($agente)"; tail -1 "$LOGS/$rama.checks" 2>/dev/null
    git diff --stat "$BASE...$rama" | tail -1; done; } >"$LOGS/RESUMEN.md"
cat "$LOGS/RESUMEN.md"
