"""Termiiiinal — konfiguracja użytkownika (~/.config/termiiiinal/config.json)."""
from __future__ import annotations

import json
import os

from .themes import THEME_ORDER

DEFAULTS = {
    "configured": False,
    "theme": "neon",
    "font_size": 13.0,
    "layout": "split",       # "split" = drzewo + shell, "plain" = tylko terminal
    "shell": None,           # None = $SHELL / autodetekcja
    "font": None,            # None = automatyczny Nerd Font
}

LAYOUTS = ("split", "plain")


def config_dir() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "termiiiinal")


def config_path() -> str:
    return os.path.join(config_dir(), "config.json")


def _sanitize(raw) -> dict:
    cfg = dict(DEFAULTS)
    if not isinstance(raw, dict):
        return cfg
    theme = raw.get("theme")
    if theme in THEME_ORDER:
        cfg["theme"] = theme
    try:
        size = float(raw.get("font_size", cfg["font_size"]))
        cfg["font_size"] = max(7.0, min(32.0, size))
    except (TypeError, ValueError):
        pass
    layout = raw.get("layout")
    if layout in LAYOUTS:
        cfg["layout"] = layout
    shell = raw.get("shell")
    if isinstance(shell, str) and shell.strip():
        cfg["shell"] = shell.strip()
    font = raw.get("font")
    if isinstance(font, str) and font.strip():
        cfg["font"] = font.strip()
    cfg["configured"] = bool(raw.get("configured", False))
    return cfg


def load_config() -> dict:
    path = config_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return _sanitize(raw)
    except FileNotFoundError:
        return dict(DEFAULTS)
    except Exception:
        return dict(DEFAULTS)


def config_exists() -> bool:
    return os.path.isfile(config_path())


def is_first_run(cfg: dict | None = None) -> bool:
    """Pierwsze uruchomienie = brak pliku konfiguracji lub configured=False."""
    if not config_exists():
        return True
    cfg = cfg if cfg is not None else load_config()
    return not bool(cfg.get("configured", False))


def save_config(cfg: dict) -> dict:
    clean = _sanitize(cfg)
    clean["configured"] = True
    path = config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    return clean


def update_config(**changes) -> dict:
    cfg = load_config()
    cfg.update(changes)
    return save_config(cfg)
