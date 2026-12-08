#!/usr/bin/env bash
set -euo pipefail

COMPLETO=""
PAQUETE=""
EXTRA=()
for arg in "$@"; do
  case "$arg" in
    --completo) COMPLETO=1 ;;
    --paquete) PAQUETE=1 ;;
    *) EXTRA+=("$arg") ;;
  esac
done

BASE="${ICARO_BASE:-https://pakkeji04.github.io/Icaro}"
DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icaro"
BIN="$HOME/.local/bin"

if [[ "$BASE" != http* ]]; then
  echo "Falta la URL base. Usa: curl -fsSL URL/i | ICARO_BASE=URL bash" >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  for pm in "pacman -S python" "apt-get install python3" "dnf install python3" "zypper install python3" "apk add python3" "xbps-install -S python3" "emerge dev-lang/python"; do
    command -v "${pm%% *}" >/dev/null 2>&1 && { echo "Falta python3. Instala con: sudo $pm" >&2; exit 1; }
  done
  echo "Falta python3." >&2
  exit 1
fi

FILES="icaro.py icaro_app.py app.html icaro.svg"
RAW=""
if [[ "$BASE" =~ ^https://([A-Za-z0-9-]+)\.github\.io/([A-Za-z0-9._-]+)/?$ ]]; then
  RAW="https://raw.githubusercontent.com/${BASH_REMATCH[1]}/${BASH_REMATCH[2]}/main"
fi

bajar() {
  if [ -n "${ICARO_SRC:-}" ]; then cp "$ICARO_SRC/$1" "$2"; return; fi
  curl -fsSL "${BASE%/}/$1" -o "$2" 2>/dev/null && return 0
  if [ -n "$RAW" ] && curl -fsSL "$RAW/$1" -o "$2"; then
    echo "  (descargado desde $RAW)" >&2
    return 0
  fi
  echo "Error al descargar ${BASE%/}/$1 (verifica URL y GitHub Pages)." >&2
  return 1
}

if [ -n "$PAQUETE" ]; then
  command -v makepkg >/dev/null 2>&1 || { echo "--paquete requiere makepkg (Arch/CachyOS)." >&2; exit 1; }
  [ "$(id -u)" -ne 0 ] || { echo "No ejecutes makepkg como root." >&2; exit 1; }
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  for f in PKGBUILD $FILES; do bajar "linux/$f" "$TMP/$f"; done
  python3 -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), "icaro.py", "exec")' "$TMP/icaro.py"
  sed -i "s|https://pakkeji04.github.io/Icaro|${BASE%/}|g" "$TMP/PKGBUILD"
  if [ -r /dev/tty ] && [ -t 1 ]; then
    (cd "$TMP" && makepkg -si --needed </dev/tty)
  else
    (cd "$TMP" && makepkg -si --needed --noconfirm)
  fi
  if [ -e "$BIN/icaro" ] && grep -q "icaro/icaro.py" "$BIN/icaro" 2>/dev/null; then
    echo "Instalación previa detectada en ~/.local/bin/icaro. Para usar solo el paquete:"
    echo "  rm ~/.local/bin/icaro ~/.local/share/applications/icaro.desktop"
  fi
  /usr/bin/icaro instalado --base "${BASE%/}" >/dev/null 2>&1 || true
  printf '\n\033[1;38;2;224;69;43m▲ Aviso:\033[0m revisa los cambios y accesos concedidos a las IAs (icaro aviso).\n'
  echo "Instalado. Terminal: icaro · App: icaro app"
  exit 0
fi

mkdir -p "$DIR" "$BIN"
for f in $FILES; do bajar "linux/$f" "$DIR/$f.new"; done
python3 -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), "icaro.py", "exec")' "$DIR/icaro.py.new"
for f in $FILES; do mv "$DIR/$f.new" "$DIR/$f"; done
printf '#!/bin/sh\nexec python3 "%s/icaro.py" "$@"\n' "$DIR" > "$BIN/icaro"
chmod +x "$BIN/icaro"
python3 "$DIR/icaro.py" instalado --base "${BASE%/}"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *)
    if [ -n "${FISH_VERSION:-}" ] || [ "$(basename "${SHELL:-}")" = fish ]; then
      echo "Añade al PATH: fish_add_path ~/.local/bin"
    else
      echo "Añade al PATH: echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.$(basename "${SHELL:-bash}")rc"
    fi
    ;;
esac

printf '\n\033[1;38;2;224;69;43m▲ Aviso:\033[0m revisa los cambios y accesos concedidos a las IAs (icaro aviso).\n\n'

if [ -n "$COMPLETO" ]; then
  if [ -r /dev/tty ] && [ -t 1 ]; then
    exec "$BIN/icaro" completo ${EXTRA[@]+"${EXTRA[@]}"} </dev/tty
  fi
  echo "Instalado. Ejecuta: icaro completo"
  exit 0
fi
if [ -z "${ICARO_NO_START:-}" ] && [ -r /dev/tty ] && [ -t 1 ]; then
  exec "$BIN/icaro" </dev/tty
fi
echo "Instalado. Terminal: icaro · App: icaro app"
