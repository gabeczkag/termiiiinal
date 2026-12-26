#!/usr/bin/env bash
# Instalator Termiiiinala dla bieżącego użytkownika (bez roota).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
DESKTOP_FILE="$APPS_DIR/termiiiinal.desktop"
ICON_FILE="$ICON_DIR/termiiiinal.svg"
LINK="$BIN_DIR/termiiiinal"
TREE_LINK="$BIN_DIR/termiiiinal-tree"
THEME_LINK="$BIN_DIR/termiiiinal-motyw"
CONFIG_LINK="$BIN_DIR/termiiiinal-konfiguracja"
SYNC_LINK="$BIN_DIR/termiiiinal-opencode-sync"
OPENCODE_LINK="$BIN_DIR/opencode"

if [[ "${1:-}" == "--uninstall" ]]; then
  rm -f "$LINK" "$TREE_LINK" "$THEME_LINK" "$CONFIG_LINK" "$SYNC_LINK" "$DESKTOP_FILE" "$ICON_FILE"
  # Usuń nakładkę opencode tylko jeśli to nasze dowiązanie.
  if [[ -L "$OPENCODE_LINK" && "$(readlink "$OPENCODE_LINK")" == "$ROOT/bin/opencode" ]]; then
    rm -f "$OPENCODE_LINK"
  fi
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
  echo "Odinstalowano Termiiiinala (menu, ikonę i polecenie termiiiinal)."
  exit 0
fi

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_DIR"

ln -sfn "$ROOT/bin/termiiiinal" "$LINK"
ln -sfn "$ROOT/bin/tree" "$TREE_LINK"
ln -sfn "$ROOT/bin/motywy" "$THEME_LINK"
ln -sfn "$ROOT/bin/konfiguracja" "$CONFIG_LINK"
ln -sfn "$ROOT/bin/termiiiinal-opencode-sync" "$SYNC_LINK"
chmod +x "$ROOT/bin/termiiiinal" "$ROOT/bin/tree" "$ROOT/bin/motywy" "$ROOT/bin/konfiguracja" \
  "$ROOT/bin/opencode" "$ROOT/bin/termiiiinal-opencode-sync" "$ROOT/install.sh"

# Nakładka opencode: synchronizuje motyw/plugin z Termiiiinalem i uruchamia prawdziwy opencode.
if [[ -e "$OPENCODE_LINK" && ! -L "$OPENCODE_LINK" ]]; then
  echo "⚠️  $OPENCODE_LINK istnieje i nie jest dowiązaniem — pomijam nakładkę opencode."
else
  if [[ -L "$OPENCODE_LINK" && "$(readlink "$OPENCODE_LINK")" != "$ROOT/bin/opencode" ]]; then
    mv "$OPENCODE_LINK" "$OPENCODE_LINK.przed-termiiiinalem"
  fi
  ln -sfn "$ROOT/bin/opencode" "$OPENCODE_LINK"
fi

install -m 644 "$ROOT/icons/termiiiinal.svg" "$ICON_FILE"

# W pliku .desktop wpisujemy bezwzględną ścieżkę, żeby działał też bez ~/.local/bin w PATH.
sed "s|^Exec=.*|Exec=$ROOT/bin/termiiiinal|" "$ROOT/termiiiinal.desktop" > "$DESKTOP_FILE"
chmod 644 "$DESKTOP_FILE"

update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

# Od razu przygotuj motywy i plugin OpenCode (jeśli opencode jest zainstalowany).
if [[ -x "$ROOT/bin/termiiiinal-opencode-sync" ]]; then
  "$ROOT/bin/termiiiinal-opencode-sync" >/dev/null 2>&1 || true
fi

echo "✅ Zainstalowano Termiiiinala:"
echo "   • polecenie:  termiiiinal  (link: $LINK)"
echo "   • drzewo:     termiiiinal-tree  (wewnątrz terminala po prostu: tree)"
echo "   • motywy:     termiiiinal-motyw  (wewnątrz terminala: motywy)"
echo "   • konfiguracja: termiiiinal-konfiguracja (wewnątrz: konfiguracja)"
echo "   • opencode:   opencode / termiiiinal-opencode-sync (motyw + pasek Termiiiinala)"
echo "   • menu app:   Termiiiinal  ($DESKTOP_FILE)"
echo "   • ikona:      $ICON_FILE"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "   ⚠️  Dodaj $BIN_DIR do PATH, aby używać polecenia 'termiiiinal'." ;;
esac
