#!/usr/bin/env bash
set -euo pipefail

COMPLETO=""
EXTRA=()
for arg in "$@"; do
  case "$arg" in
    --completo) COMPLETO=1 ;;
    *) EXTRA+=("$arg") ;;
  esac
done

BASE="${ICARO_BASE:-https://pakkeji04.github.io/Icaro}"
DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icaro"
BIN="$HOME/.local/bin"

if [[ "$BASE" != http* ]]; then
  echo "Falta la URL de tu sitio. Usa: curl -fsSL URL/i | ICARO_BASE=URL bash" >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  for pm in "pacman -S python" "apt-get install python3" "dnf install python3" "zypper install python3" "apk add python3" "xbps-install -S python3" "emerge dev-lang/python"; do
    command -v "${pm%% *}" >/dev/null 2>&1 && { echo "Falta python3. Instálalo con: sudo $pm" >&2; exit 1; }
  done
  echo "Falta python3." >&2; exit 1
fi

mkdir -p "$DIR" "$BIN"
for f in icaro.py app.html icaro.svg; do
  if [ -n "${ICARO_SRC:-}" ]; then
    cp "$ICARO_SRC/linux/$f" "$DIR/$f.new"
  else
    curl -fsSL "${BASE%/}/linux/$f" -o "$DIR/$f.new"
  fi
done
python3 -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), "icaro.py", "exec")' "$DIR/icaro.py.new"
for f in icaro.py app.html icaro.svg; do mv "$DIR/$f.new" "$DIR/$f"; done
printf '#!/bin/sh\nexec python3 "%s/icaro.py" "$@"\n' "$DIR" > "$BIN/icaro"
chmod +x "$BIN/icaro"
python3 "$DIR/icaro.py" instalado --base "${BASE%/}"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *)
    if [ -n "${FISH_VERSION:-}" ] || [ "$(basename "${SHELL:-}")" = fish ]; then
      echo "Añade icaro al PATH:  fish_add_path ~/.local/bin"
    else
      echo "Añade icaro al PATH:  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.$(basename "${SHELL:-bash}")rc"
    fi
    ;;
esac

printf '\n\033[1;38;2;224;69;43m▲ Aviso:\033[0m revisar los cambios y decidir qué acceso das a las IAs a tu equipo y a tus cuentas es responsabilidad tuya (icaro aviso).\n\n'

if [ -n "$COMPLETO" ]; then
  if [ -r /dev/tty ] && [ -t 1 ]; then
    exec "$BIN/icaro" completo ${EXTRA[@]+"${EXTRA[@]}"} </dev/tty
  fi
  echo "Instalado. Completa la instalación con: icaro completo"
  exit 0
fi
if [ -z "${ICARO_NO_START:-}" ] && [ -r /dev/tty ] && [ -t 1 ]; then
  exec "$BIN/icaro" </dev/tty
fi
echo "Listo. Terminal de IA: icaro · App: icaro app (o Ícaro en el menú de aplicaciones)"
