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
  echo "Falta la URL de tu sitio. Usa: curl -fsSL URL/i | ICARO_BASE=URL bash" >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  for pm in "pacman -S python" "apt-get install python3" "dnf install python3" "zypper install python3" "apk add python3" "xbps-install -S python3" "emerge dev-lang/python"; do
    command -v "${pm%% *}" >/dev/null 2>&1 && { echo "Falta python3. Instálalo con: sudo $pm" >&2; exit 1; }
  done
  echo "Falta python3." >&2; exit 1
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
    echo "  (${BASE%/}/$1 no respondió; descargado desde $RAW)" >&2
    return 0
  fi
  echo "No se pudo descargar ${BASE%/}/$1 (404: revisa mayúsculas y minúsculas en la dirección y que GitHub Pages esté activo)." >&2
  return 1
}

if [ -n "$PAQUETE" ]; then
  command -v makepkg >/dev/null 2>&1 || { echo "--paquete es para Arch y derivadas (CachyOS, EndeavourOS, Manjaro…): no encontré makepkg." >&2; exit 1; }
  [ "$(id -u)" -ne 0 ] || { echo "makepkg no se ejecuta como root: usa tu usuario normal (pedirá sudo para instalar)." >&2; exit 1; }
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
    echo "Tienes también la instalación de usuario (~/.local/bin/icaro), que tiene prioridad en el PATH. Para usar solo el paquete:"
    echo "  rm ~/.local/bin/icaro ~/.local/share/applications/icaro.desktop"
  fi
  /usr/bin/icaro instalado --base "${BASE%/}" >/dev/null 2>&1 || true
  printf '\n\033[1;38;2;224;69;43m▲ Aviso:\033[0m revisar los cambios y decidir qué acceso das a las IAs a tu equipo y a tus cuentas es responsabilidad tuya (icaro aviso).\n'
  echo "Listo: paquete icaro instalado. Terminal de IA: icaro · App: Ícaro en el menú de aplicaciones (o icaro app)."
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
