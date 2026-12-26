#!/usr/bin/env bash
# Termiiiinal — auto-instalator: rozwiązuje zależności, czcionkę Nerd Font,
# GitHub CLI (gh) i instaluje aplikację dla bieżącego użytkownika (bez roota;
# sudo tylko wtedy, gdy trzeba doinstalować pakiety systemowe).
set -euo pipefail

SELF_DIR=""
if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
  SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
if [[ -n "$SELF_DIR" && -x "$SELF_DIR/bin/termiiiinal" ]]; then
  ROOT="$SELF_DIR"
else
  # Uruchomienie przez `curl ... | bash` (albo skrypt poza repozytorium):
  # instalator pobierze aplikację do ~/.local/share/termiiiinal.
  ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/termiiiinal"
fi
ARCHIVE_URL="${TERMIIIINAL_ARCHIVE_URL:-https://codeload.github.com/gabeczkag/termiiiinal/tar.gz/refs/heads/main}"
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
PYTHON="${PYTHON:-python3}"

UNINSTALL=0
SKIP_DEPS=0
SKIP_FONT=0
SKIP_GH=0

usage() {
  cat <<'EOF'
Użycie: ./install.sh [opcje]

Bez opcji automatycznie:
  • sprawdza i doinstalowuje brakujące zależności (GTK4, PyGObject, Pango, Cairo),
  • pobiera czcionkę MesloLGS Nerd Font, jeśli nie ma żadnej czcionki Nerd Font,
  • pobiera GitHub CLI (gh) do ~/.local/bin, jeśli go brakuje,
  • tworzy dowiązania termiiiinal / tree / motywy / konfiguracja,
  • instaluje nakładkę opencode i synchronizuje motywy/plugin OpenCode.

Opcje:
  --skip-deps, --no-deps     nie instaluj pakietów systemowych
  --skip-font, --no-font     nie pobieraj czcionki Nerd Font
  --skip-gh, --no-gh         nie instaluj GitHub CLI
  --uninstall                usuń dowiązania, wpis w menu i ikonę
  -h, --help                 ta pomoc
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --uninstall) UNINSTALL=1 ;;
    --skip-deps|--no-deps) SKIP_DEPS=1 ;;
    --skip-font|--no-font) SKIP_FONT=1 ;;
    --skip-gh|--no-gh) SKIP_GH=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Nieznana opcja: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

have() { command -v "$1" >/dev/null 2>&1; }
log() { printf '%s\n' "$*"; }

if [[ "$UNINSTALL" -eq 1 ]]; then
  rm -f "$LINK" "$TREE_LINK" "$THEME_LINK" "$CONFIG_LINK" "$SYNC_LINK" "$DESKTOP_FILE" "$ICON_FILE"
  if [[ -L "$OPENCODE_LINK" && "$(readlink "$OPENCODE_LINK")" == "$ROOT/bin/opencode" ]]; then
    rm -f "$OPENCODE_LINK"
  fi
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
  log "Odinstalowano Termiiiinala (menu, ikonę i polecenia termiiiinal)."
  exit 0
fi

download_file() { # url dest
  local url="$1" dest="$2"
  if have curl; then
    curl -fsSL --retry 2 --max-time 180 "$url" -o "$dest"
  elif have wget; then
    wget -qO "$dest" "$url"
  elif have "$PYTHON"; then
    "$PYTHON" - "$url" "$dest" <<'PY'
import sys, urllib.request
req = urllib.request.Request(sys.argv[1], headers={"User-Agent": "termiiiinal-installer"})
with urllib.request.urlopen(req, timeout=180) as r, open(sys.argv[2], "wb") as f:
    while True:
        chunk = r.read(65536)
        if not chunk:
            break
        f.write(chunk)
PY
  else
    return 1
  fi
}

py_stack_ok() {
  have "$PYTHON" && "$PYTHON" - <<'PY' >/dev/null 2>&1
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Pango, PangoCairo  # noqa: F401
import cairo  # noqa: F401
PY
}

run_privileged() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
  elif have sudo; then
    if [[ -t 0 ]] || sudo -n true 2>/dev/null; then
      sudo "$@"
    else
      log "⚠️  Potrzebne są uprawnienia roota (sudo) — uruchom ręcznie: sudo $*"
      return 1
    fi
  else
    log "⚠️  Brak sudo — doinstaluj zależności ręcznie (sudo $*)"
    return 1
  fi
}

resolve_deps() {
  if py_stack_ok; then
    log "✓ Zależności Pythona / GTK4 / Pango / Cairo są OK"
    return 0
  fi
  log "→ Brakuje Pythona lub GTK4/Pango/Cairo — próbuję doinstalować..."
  if have pacman; then
    run_privileged pacman -S --needed --noconfirm \
      python python-gobject gtk4 pango cairo python-cairo git xdg-utils curl
  elif have apt-get; then
    run_privileged apt-get update && run_privileged apt-get install -y \
      python3 python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-pango-1.0 \
      python3-cairo git xdg-utils curl
  elif have dnf; then
    run_privileged dnf install -y \
      python3 python3-gobject gtk4 pango cairo python3-cairo git xdg-utils curl
  elif have zypper; then
    run_privileged zypper --non-interactive install \
      python3 python3-gobject typelib-1_0-Gtk-4_0 typelib-1_0-Pango-1_0 \
      cairo python3-cairo git xdg-utils curl
  else
    log "❌ Nie rozpoznano menedżera pakietów (pacman/apt-get/dnf/zypper)."
    log "   Zainstaluj ręcznie: Python 3, PyGObject, GTK4, Pango, PangoCairo, pycairo."
    return 1
  fi
  if py_stack_ok; then
    log "✓ Zależności doinstalowane"
    return 0
  fi
  log "❌ Nadal brakuje zależności Pythona/GTK4 — sprawdź komunikaty powyżej."
  return 1
}

nerd_font_ok() {
  if ! have fc-list; then
    return 0   # brak fc-list: nie zgadujemy, nie pobieramy na siłę
  fi
  local families
  families="$(fc-list : family 2>/dev/null || true)"
  grep -qiE \
    'MesloLGS Nerd Font Mono|MesloLGDZ Nerd Font Mono|JetBrainsMono Nerd Font Mono|FantasqueSansM Nerd Font Mono|Hack Nerd Font' \
    <<<"$families"
}

resolve_font() {
  if nerd_font_ok; then
    log "✓ Czcionka Nerd Font jest dostępna"
    return 0
  fi
  log "→ Brak czcionki Nerd Font — pobieram MesloLGS Nerd Font..."
  local tmp dest count f
  tmp="$(mktemp -d)"
  dest="$HOME/.local/share/fonts/MesloLGS-NF"
  if ! download_file "https://github.com/ryanoasis/nerd-fonts/releases/latest/download/Meslo.zip" "$tmp/Meslo.zip"; then
    log "⚠️  Nie udało się pobrać czcionki — ikony mogą wymagać ręcznej instalacji Nerd Font."
    rm -rf "$tmp"
    return 0
  fi
  mkdir -p "$dest" "$tmp/x"
  if have unzip; then
    unzip -qo "$tmp/Meslo.zip" -d "$tmp/x" || true
  elif have "$PYTHON"; then
    "$PYTHON" - "$tmp/Meslo.zip" "$tmp/x" <<'PY' || true
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    z.extractall(sys.argv[2])
PY
  fi
  count=0
  # Bierzemy tylko wariant MesloLGS Nerd Font Mono (4 style), nie całe 200 MB zipa.
  while IFS= read -r -d '' f; do
    cp -f "$f" "$dest/"
    count=$((count + 1))
  done < <(find "$tmp/x" -type f -iname 'MesloLGSNerdFontMono-*.ttf' -print0 2>/dev/null)
  if [[ "$count" -eq 0 ]]; then
    while IFS= read -r -d '' f; do
      cp -f "$f" "$dest/"
      count=$((count + 1))
    done < <(find "$tmp/x" -type f \( -iname '*.ttf' -o -iname '*.otf' \) -print0 2>/dev/null | head -z -n 8 2>/dev/null || true)
  fi
  if [[ "$count" -gt 0 ]]; then
    mkdir -p "$HOME/.local/share/fonts"
    if have fc-cache; then fc-cache -f "$HOME/.local/share/fonts" >/dev/null 2>&1 || true; fi
    log "✓ Zainstalowano czcionkę Nerd Font ($count plików) w $dest"
  else
    log "⚠️  Archiwum czcionki nie zawierało plików TTF/OTF."
  fi
  rm -rf "$tmp"
}

resolve_gh() {
  if have gh; then
    log "✓ GitHub CLI (gh) jest zainstalowany"
    return 0
  fi
  if ! have "$PYTHON"; then
    log "⚠️  Brak Pythona — pomijam automatyczną instalację gh."
    return 0
  fi
  log "→ Brak GitHub CLI — pobieram gh do ~/.local/bin..."
  mkdir -p "$BIN_DIR"
  if "$PYTHON" - <<'PY'
import io, json, os, platform, tarfile, urllib.request

arch = platform.machine().lower()
asset_arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(arch)
if not asset_arch:
    raise SystemExit(1)
headers = {"User-Agent": "termiiiinal-installer"}
req = urllib.request.Request("https://api.github.com/repos/cli/cli/releases/latest", headers=headers)
with urllib.request.urlopen(req, timeout=30) as r:
    tag = json.load(r)["tag_name"]
ver = tag.lstrip("v")
url = f"https://github.com/cli/cli/releases/download/{tag}/gh_{ver}_linux_{asset_arch}.tar.gz"
with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as r:
    data = r.read()
dest = os.path.join(os.path.expanduser("~"), ".local", "bin", "gh")
tmp = dest + ".tmp"
with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
    member = next(m for m in tf.getmembers() if m.name.endswith("/bin/gh"))
    f = tf.extractfile(member)
    with open(tmp, "wb") as out:
        out.write(f.read())
os.chmod(tmp, 0o755)
os.replace(tmp, dest)
PY
  then
    hash -r 2>/dev/null || true
    log "✓ Zainstalowano GitHub CLI: $("$BIN_DIR/gh" --version 2>/dev/null | head -n 1)"
  else
    log "⚠️  Nie udało się pobrać gh — możesz zainstalować go później ręcznie."
  fi
}

bootstrap_repo() {
  local tmp src old
  tmp="$(mktemp -d)"
  log "→ Pobieram najnowszą wersję Termiiiinala..."
  if ! download_file "$ARCHIVE_URL" "$tmp/repo.tar.gz"; then
    log "❌ Nie udało się pobrać Termiiiinala z $ARCHIVE_URL"
    rm -rf "$tmp"
    exit 1
  fi
  if have tar; then
    tar -xzf "$tmp/repo.tar.gz" -C "$tmp" || { log "❌ Nie udało się rozpakować archiwum."; rm -rf "$tmp"; exit 1; }
  elif have "$PYTHON"; then
    "$PYTHON" - "$tmp/repo.tar.gz" "$tmp" <<'PY' || { log "❌ Nie udało się rozpakować archiwum."; rm -rf "$tmp"; exit 1; }
import sys, tarfile
with tarfile.open(sys.argv[1], "r:gz") as t:
    t.extractall(sys.argv[2])
PY
  else
    log "❌ Brak tar/Pythona do rozpakowania archiwum."
    rm -rf "$tmp"
    exit 1
  fi
  src="$(find "$tmp" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  if [[ -z "$src" || ! -x "$src/bin/termiiiinal" ]]; then
    log "❌ Pobrane archiwum nie zawiera Termiiiinala."
    rm -rf "$tmp"
    exit 1
  fi
  mkdir -p "$(dirname "$ROOT")"
  old="$ROOT.old.$$"
  if [[ -e "$ROOT" ]]; then mv "$ROOT" "$old" 2>/dev/null || true; fi
  if ! mv "$src" "$ROOT" 2>/dev/null; then
    mkdir -p "$ROOT"
    cp -a "$src/." "$ROOT/"
  fi
  rm -rf "$old" "$tmp"
  log "✓ Termiiiinal pobrany do $ROOT"
}

log "🚀 Termiiiinal — auto-instalator"

if [[ ! -x "$ROOT/bin/termiiiinal" ]]; then
  bootstrap_repo
fi

if [[ "$SKIP_DEPS" -eq 0 ]]; then
  resolve_deps || exit 1
else
  log "• Pomijam zależności systemowe (--skip-deps)"
  py_stack_ok || log "⚠️  Uwaga: nadal brakuje Pythona/GTK4/Pango/Cairo."
fi

if [[ "$SKIP_FONT" -eq 0 ]]; then
  resolve_font
else
  log "• Pomijam czcionkę Nerd Font (--skip-font)"
fi

if [[ "$SKIP_GH" -eq 0 ]]; then
  resolve_gh
else
  log "• Pomijam GitHub CLI (--skip-gh)"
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
  log "⚠️  $OPENCODE_LINK istnieje i nie jest dowiązaniem — pomijam nakładkę opencode."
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

# Od razu przygotuj motywy i plugin OpenCode.
if [[ -x "$ROOT/bin/termiiiinal-opencode-sync" ]]; then
  "$ROOT/bin/termiiiinal-opencode-sync" >/dev/null 2>&1 || true
fi

log "✅ Zainstalowano Termiiiinala:"
log "   • polecenie:  termiiiinal  (link: $LINK)"
log "   • drzewo:     termiiiinal-tree  (wewnątrz terminala po prostu: tree)"
log "   • motywy:     termiiiinal-motyw  (wewnątrz terminala: motywy)"
log "   • konfiguracja: termiiiinal-konfiguracja (wewnątrz: konfiguracja)"
log "   • opencode:   opencode / termiiiinal-opencode-sync (motyw + pasek Termiiiinala)"
log "   • menu app:   Termiiiinal  ($DESKTOP_FILE)"
log "   • ikona:      $ICON_FILE"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) log "   ⚠️  Dodaj $BIN_DIR do PATH, aby używać polecenia 'termiiiinal'." ;;
esac
