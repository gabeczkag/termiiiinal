"""Termiiiinal ↔ OpenCode: motywy, plugin paska statusu i synchronizacja.

OpenCode (v2) czyta ustawienia terminala z ``$XDG_CONFIG_HOME/opencode/cli.json``,
motywy z ``.../themes/<nazwa>.json``, a pluginy TUI odkrywa w
``.../plugins/<nazwa>/{index.ts,tui.ts}``.

Ten moduł:
- generuje kompletne motywy OpenCode V2 dla wszystkich motywów Termiiiinala
  (``termiiiinal-neon``, ``termiiiinal-matrix``, …), odwzorowując paletę 1:1,
- instaluje plugin ``termiiiinal-shell`` (pasek z danymi normalnego shella:
  ``user@host · katalog · powłoka · gałąź · model``),
- scala ``cli.json`` (zachowując inne ustawienia użytkownika) i ustawia
  aktywny motyw ``termiiiinal-<motyw>``.

Moduł nie zależy od GTK — można go testować bez wyświetlacza.
"""
from __future__ import annotations

import json
import os

from .config import load_config
from .themes import THEME_ORDER, THEMES, resolve_theme

SCHEMA_URL = "https://opencode.ai/theme.json"
CLI_SCHEMA_URL = "https://opencode.ai/v2/cli.json"
THEME_PREFIX = "termiiiinal-"
PLUGIN_NAME = "termiiiinal-shell"
PLUGIN_ID = "termiiiinal.shell"

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "opencode_assets", PLUGIN_NAME)


def opencode_config_dir(env: dict | None = None) -> str:
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or os.path.join(
        env.get("HOME") or os.path.expanduser("~"), ".config")
    return os.path.join(base, "opencode")


def theme_label(name: str) -> str:
    return THEME_PREFIX + (name if name in THEMES else "neon")


# ---------------------------------------------------------------------------
# Kolory i generowanie motywu OpenCode V2
# ---------------------------------------------------------------------------

def _rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _hex(rgb) -> str:
    r, g, b = (max(0, min(255, int(round(v)))) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _mix(a: str, b: str, t: float) -> str:
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    return _hex((ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t))


def _hue_scale(color: str, bg: str) -> dict:
    """Skala 100..900 w ciemnym motywie: 100 najjaśniejszy, 900 najciemniejszy."""
    return {
        "100": _mix(color, "#ffffff", 0.68),
        "200": _mix(color, "#ffffff", 0.45),
        "300": _mix(color, "#ffffff", 0.22),
        "400": color,
        "500": _mix(color, bg, 0.32),
        "600": _mix(color, bg, 0.56),
        "700": _mix(color, bg, 0.72),
        "800": _mix(color, bg, 0.86),
        "900": _mix(color, bg, 0.94),
    }


def _gray_scale(bg: str, fg: str) -> dict:
    return {
        "100": fg,
        "200": _mix(fg, bg, 0.16),
        "300": _mix(fg, bg, 0.38),
        "400": _mix(fg, bg, 0.52),
        "500": _mix(fg, bg, 0.64),
        "600": _mix(fg, bg, 0.75),
        "700": _mix(fg, bg, 0.85),
        "800": _mix(fg, bg, 0.93),
        "900": bg,
    }


def opencode_theme_document(name: str) -> dict:
    """Zwraca kompletny dokument motywu OpenCode V2 dla motywu Termiiiinala."""
    t = resolve_theme(name)
    bg = t["bg"]
    fg = t["fg"]
    pal = t["palette"]
    red, green, yellow, blue = pal[1], pal[2], pal[3], pal[4]
    purple, cyan = pal[5], pal[6]
    accent = t["cursor"]
    sel_bg = t["selection_bg"]
    sel_fg = t["selection_fg"]

    muted = _mix(fg, bg, 0.55)
    faint = _mix(fg, bg, 0.36)
    border = _mix(fg, bg, 0.26)
    scrollbar = _mix(fg, bg, 0.42)
    raised_base = _mix(bg, fg, 0.075)
    raised_high = _mix(bg, fg, 0.125)
    raised_max = _mix(bg, fg, 0.19)
    added_bg = _mix(bg, green, 0.16)
    removed_bg = _mix(bg, red, 0.16)
    added_bg_num = _mix(bg, green, 0.10)
    removed_bg_num = _mix(bg, red, 0.10)

    base = {
        "categorical": ["cyan", "purple", "green", "orange", "red"],
        "text": {
            "base": fg,
            "muted": muted,
            "faint": faint,
            "selection": sel_fg,
            "action": {
                "primary": {
                    "base": fg,
                    "$disabled": muted,
                    "$focused": fg,
                    "$selected": accent,
                },
                "secondary": {
                    "base": muted,
                    "$hovered": fg,
                    "$focused": accent,
                },
                "destructive": {
                    "base": bg,
                    "$disabled": muted,
                },
            },
            "formfield": {
                "base": fg,
                "$hovered": accent,
                "$focused": accent,
                "$pressed": accent,
                "$disabled": muted,
                "$selected": accent,
            },
            "feedback": {
                "error": {"base": red},
                "warning": {"base": yellow},
                "success": {"base": green},
                "info": {"base": blue},
            },
        },
        "background": {
            "base": bg,
            "selection": sel_bg,
            "raised": {
                "base": raised_base,
                "high": raised_high,
                "max": raised_max,
            },
            "action": {
                "primary": {
                    "base": "transparent",
                    "$hovered": raised_base,
                    "$focused": sel_bg,
                    "$selected": "transparent",
                },
                "secondary": {"base": "transparent"},
                "destructive": {"base": red},
            },
            "formfield": {"base": bg},
            "feedback": {
                "error": {"base": bg},
                "warning": {"base": bg},
                "success": {"base": bg},
                "info": {"base": bg},
            },
        },
        "border": {"base": border},
        "scrollbar": {"base": scrollbar},
        "diff": {
            "text": {
                "added": green,
                "removed": red,
                "context": muted,
                "hunkHeader": cyan,
            },
            "background": {
                "added": added_bg,
                "removed": removed_bg,
                "context": raised_base,
            },
            "highlight": {
                "added": pal[10],
                "removed": pal[9],
            },
            "lineNumber": {
                "text": muted,
                "background": {
                    "added": added_bg_num,
                    "removed": removed_bg_num,
                },
            },
        },
        "syntax": {
            "comment": muted,
            "keyword": purple,
            "function": blue,
            "variable": red,
            "string": green,
            "number": yellow,
            "type": cyan,
            "operator": accent,
            "punctuation": fg,
        },
        "markdown": {
            "text": fg,
            "heading": purple,
            "link": blue,
            "linkText": cyan,
            "code": green,
            "blockQuote": yellow,
            "emphasis": yellow,
            "strong": purple,
            "horizontalRule": muted,
            "listItem": blue,
            "listEnumeration": cyan,
            "image": purple,
            "imageText": cyan,
            "codeBlock": fg,
        },
        "@dialog": {
            "background": {
                "base": raised_base,
                "action": {
                    "primary": {"$hovered": raised_max},
                    "secondary": {"$hovered": raised_max},
                },
            },
            "@footer": {
                "text": {"muted": _mix(fg, bg, 0.30)},
            },
        },
    }

    orange = _mix(red, yellow, 0.5)
    dark = {
        "hue": {
            "gray": _gray_scale(bg, fg),
            "red": _hue_scale(red, bg),
            "orange": _hue_scale(orange, bg),
            "yellow": _hue_scale(yellow, bg),
            "green": _hue_scale(green, bg),
            "cyan": _hue_scale(cyan, bg),
            "blue": _hue_scale(blue, bg),
            "purple": _hue_scale(purple, bg),
            "accent": "$hue.cyan",
            "interactive": "$hue.blue",
            "neutral": "$hue.gray",
        },
    }
    return {"$schema": SCHEMA_URL, "base": base, "dark": dark}


def theme_document_text(name: str) -> str:
    return json.dumps(opencode_theme_document(name), ensure_ascii=False, indent=2) + "\n"


# ---------------------------------------------------------------------------
# Zapis plików i synchronizacja
# ---------------------------------------------------------------------------

def _atomic_write(path: str, text: str) -> bool:
    """Zapisuje tylko gdy treść się zmieniła; zwraca True jeśli zapisano."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def _read_json_dict(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Nieprawidłowy plik {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"Plik {path} nie zawiera obiektu JSON")
    return raw


def resolve_theme_name(theme: str | None = None, env: dict | None = None) -> str:
    """Wybiera motyw do zsynchronizowania z OpenCode.

    Kolejność: jawny argument → zapisana konfiguracja Termiiiinala (aktualna
    także po zmianie motywu w locie) → TERMIIIINAL_THEME → neon.
    """
    env = os.environ if env is None else env
    if theme in THEMES:
        return theme
    try:
        cfg = load_config()
        if cfg.get("configured") and cfg.get("theme") in THEMES:
            return cfg["theme"]
    except Exception:
        pass
    env_theme = env.get("TERMIIIINAL_THEME")
    if env_theme in THEMES:
        return env_theme
    return "neon"


def install_plugin(config_dir: str) -> list[str]:
    """Kopiuje plugin TUI do <config>/plugins/termiiiinal-shell/."""
    target = os.path.join(config_dir, "plugins", PLUGIN_NAME)
    written = []
    for filename in ("index.ts", "tui.ts"):
        src = os.path.join(ASSETS_DIR, filename)
        with open(src, "r", encoding="utf-8") as f:
            content = f.read()
        dst = os.path.join(target, filename)
        if _atomic_write(dst, content):
            written.append(dst)
    return written


def sync_opencode_integration(theme: str | None = None, *,
                              env: dict | None = None) -> dict:
    """Synchronizuje motywy, plugin i ``cli.json`` OpenCode z Termiiiinalem.

    Zwraca słownik z informacjami (motyw, ścieżki, lista zmienionych plików).
    Nie uruchamia OpenCode; można wywoływać bezpiecznie przy każdej zmianie
    motywu (OpenCode przeładowuje ``cli.json`` na żywo).
    """
    env = os.environ if env is None else env
    theme_name = resolve_theme_name(theme, env)
    config_dir = opencode_config_dir(env)

    changed: list[str] = []

    # 1. Wszystkie motywy Termiiiinala jako motywy OpenCode V2.
    themes_dir = os.path.join(config_dir, "themes")
    for name in THEME_ORDER:
        path = os.path.join(themes_dir, f"{THEME_PREFIX}{name}.json")
        if _atomic_write(path, theme_document_text(name)):
            changed.append(path)

    # 2. Plugin paska statusu (odkrywany automatycznie z plugins/).
    changed.extend(install_plugin(config_dir))

    # 3. cli.json — scal, nie nadpisuj innych ustawień użytkownika.
    cli_path = os.path.join(config_dir, "cli.json")
    cli = _read_json_dict(cli_path)
    cli.setdefault("$schema", CLI_SCHEMA_URL)
    current_theme = cli.get("theme") if isinstance(cli.get("theme"), dict) else {}
    new_theme = dict(current_theme)
    new_theme["name"] = theme_label(theme_name)
    new_theme["mode"] = "dark"
    cli["theme"] = new_theme
    cli_text = json.dumps(cli, ensure_ascii=False, indent=2) + "\n"
    if _atomic_write(cli_path, cli_text):
        changed.append(cli_path)

    return {
        "theme": theme_name,
        "opencode_theme": theme_label(theme_name),
        "config_dir": config_dir,
        "cli_path": cli_path,
        "plugin_dir": os.path.join(config_dir, "plugins", PLUGIN_NAME),
        "changed": changed,
    }


def find_real_opencode(exclude: list[str] | None = None,
                       env: dict | None = None) -> str | None:
    """Znajduje prawdziwy binarny/openCode, pomijając naszą nakładkę."""
    env = os.environ if env is None else env
    excluded = [os.path.realpath(p) for p in (exclude or [])]
    own_dir = os.path.dirname(os.path.realpath(__file__))
    # katalog bin/ projektu (nakładka opencode) — nie może wskazywać sama na siebie
    project_bin = os.path.realpath(os.path.join(own_dir, "..", "bin"))
    for directory in env.get("PATH", "").split(os.pathsep):
        if not directory:
            continue
        if os.path.realpath(directory) == project_bin:
            continue
        candidate = os.path.join(directory, "opencode")
        if not os.path.isfile(candidate) or not os.access(candidate, os.X_OK):
            continue
        real = os.path.realpath(candidate)
        if real in excluded:
            continue
        if real.startswith(project_bin + os.sep) or real == project_bin:
            continue
        return candidate
    home = env.get("HOME") or os.path.expanduser("~")
    for candidate in (
        os.path.join(home, ".opencode", "bin", "opencode"),
        os.path.join(home, ".local", "bin", "opencode"),
        "/usr/local/bin/opencode",
        "/usr/bin/opencode",
    ):
        if not os.path.isfile(candidate) or not os.access(candidate, os.X_OK):
            continue
        real = os.path.realpath(candidate)
        if real in excluded or real.startswith(project_bin + os.sep):
            continue
        return candidate
    return None


def main(argv=None) -> int:
    """CLI: termiiiinal-opencode-sync [motyw] [--print]."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="termiiiinal-opencode-sync",
        description="Synchronizuje motyw i plugin OpenCode z Termiiiinalem.",
    )
    parser.add_argument("theme", nargs="?", choices=THEME_ORDER,
                        help="motyw Termiiiinala (domyślnie aktywny z konfiguracji)")
    parser.add_argument("--print", dest="show", action="store_true",
                        help="pokaż wygenerowany motyw OpenCode jako JSON")
    args = parser.parse_args(argv)
    if args.show:
        name = args.theme or resolve_theme_name()
        print(theme_document_text(name), end="")
        return 0
    try:
        info = sync_opencode_integration(args.theme)
    except ValueError as exc:
        print(f"termiiiinal-opencode-sync: {exc}", file=__import__("sys").stderr)
        return 1
    print(f"OpenCode zsynchronizowany z Termiiiinalem: motyw {info['opencode_theme']} "
          f"({len(info['changed'])} zmienionych plików)")
    print(f"  config: {info['cli_path']}")
    print(f"  plugin: {info['plugin_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
