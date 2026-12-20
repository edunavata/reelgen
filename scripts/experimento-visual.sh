#!/usr/bin/env bash
# Ejecuta el código experimental con dependencias de solo lectura y red aislada.
set -euo pipefail

raiz=$(cd -- "$(dirname -- "$0")/.." && pwd)
salida="${1:-$raiz/videos/demos-visuales/experimento}"
mkdir -p "$salida"
salida=$(cd -- "$salida" && pwd)
node=$(realpath "$(command -v node)")
remotion="$raiz/remotion"
navegador=$(find "$remotion/node_modules/.remotion" -type f -name chrome-headless-shell -print -quit)
if [[ -z "$navegador" ]]; then
  printf '%s\n' 'Instala el navegador local de Remotion antes del experimento.' >&2
  exit 1
fi
navegador="/app/${navegador#"$remotion/"}"

for estrategia in Personalizada Parametrizada Hibrida; do
  /usr/bin/time -p bwrap --die-with-parent --unshare-net --unshare-pid --unshare-ipc --clearenv \
    --ro-bind /usr /usr --ro-bind /lib /lib --ro-bind /lib64 /lib64 \
    --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/ld.so.cache /etc/ld.so.cache \
    --ro-bind "$node" /opt/node --proc /proc --dev /dev --tmpfs /tmp \
    --ro-bind "$remotion/src" /app/src --ro-bind "$remotion/experimentos" /app/experimentos \
    --ro-bind "$remotion/node_modules" /app/node_modules \
    --ro-bind "$remotion/tsconfig.json" /app/tsconfig.json \
    --bind "$salida" /out --setenv HOME /tmp --setenv PATH /usr/bin:/bin --chdir /app \
    /opt/node node_modules/@remotion/cli/remotion-cli.js render experimentos/index.tsx "$estrategia" \
      "/out/$estrategia.mp4" --browser-executable="$navegador" --concurrency=2 --gl=swangle --log=error 2>&1 | tee "$salida/$estrategia.log"
done
