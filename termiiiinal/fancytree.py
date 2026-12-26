"""Termiiiinal — super fancy drzewo katalogów rysowane w terminalu.

Funkcje:
- ikony Nerd Font / Font Awesome dopasowane do każdego pliku i folderu,
- kolory truecolor (24-bit) z gradientami: ramka, tytuł, gałęzie, ikony,
- rozmiary plików, liczba elementów w katalogach, znaczniki wykonywalności,
  dowiązania symboliczne, statusy git (M/A/D/R/??), gałąź git w nagłówku,
- polska data i godzina w nagłówku, podsumowanie na dole,
- ukrywanie plików zaczynających się kropką i ciężkich katalogów (--all pokazuje),
- tryb `--watch` (odświeżanie na żywo), `--depth`, `--no-icons`, `--no-color`…

Moduł nie zależy od GTK — można go testować bez wyświetlacza.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache

from . import VERSION
from .nerd_icons import icon as nf_icon
from .themes import THEME_ORDER, hex_to_rgb, resolve_theme

WEEKDAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
              "lipca", "sierpnia", "września", "października", "listopada", "grudnia"]

HEAVY_DIRS = {
    "node_modules", "__pycache__", ".git", ".hg", ".svn", ".venv", "venv",
    "target", "dist", "build", ".idea", ".vscode", ".cache", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", ".tox", ".next", ".nuxt", "coverage",
    ".gradle", ".parcel-cache", ".turbo", ".svelte-kit",
}

# ---------------------------------------------------------------------------
# Ikony i kolory
# ---------------------------------------------------------------------------

DIR_ICONS = {
    ".git": ("git", "git"), ".github": ("github", "git"), ".gitlab": ("gitlab", "git"),
    "node_modules": ("npm", "node"), ".venv": ("python", "python"),
    "venv": ("python", "python"), "env": ("python", "python"),
    "__pycache__": ("python", "python"), "target": ("rust", "rust"),
    "dist": ("cube", "archive"), "build": ("cube", "archive"),
    "vendor": ("archive", "archive"), "tests": ("flask", "data"),
    "test": ("flask", "data"), "spec": ("flask", "data"),
    "__tests__": ("flask", "data"), "docs": ("book", "docs"),
    "doc": ("book", "docs"), "assets": ("image", "image"),
    "images": ("image", "image"), "img": ("image", "image"),
    "icons": ("image", "image"), "fonts": ("font", "docs"),
    "scripts": ("shell", "terminal"), "bin": ("terminal", "terminal"),
    ".config": ("gear", "config"), ".ssh": ("key", "lock"),
    ".cache": ("bolt", "archive"), ".idea": ("gear", "config"),
    ".vscode": ("gear", "config"),
}

NAME_ICONS = {
    "readme": ("book", "docs"), "readme.md": ("book", "docs"),
    "readme.txt": ("book", "docs"), "readme.rst": ("book", "docs"),
    "license": ("certificate", "lock"), "license.md": ("certificate", "lock"),
    "license.txt": ("certificate", "lock"), "licence": ("certificate", "lock"),
    "copying": ("certificate", "lock"), "changelog": ("list", "docs"),
    "changelog.md": ("list", "docs"), "makefile": ("makefile", "config"),
    "gnumakefile": ("makefile", "config"), "cmakelists.txt": ("wrench", "config"),
    "justfile": ("wrench", "config"), "dockerfile": ("docker", "docker"),
    "docker-compose.yml": ("docker", "docker"), "docker-compose.yaml": ("docker", "docker"),
    "compose.yml": ("docker", "docker"), "compose.yaml": ("docker", "docker"),
    "package.json": ("npm", "node"), "package-lock.json": ("npm", "node"),
    "yarn.lock": ("npm", "node"), "pnpm-lock.yaml": ("npm", "node"),
    "bun.lockb": ("npm", "node"), "cargo.toml": ("rust", "rust"),
    "cargo.lock": ("rust", "rust"), "pyproject.toml": ("python", "python"),
    "requirements.txt": ("python", "python"), "requirements-dev.txt": ("python", "python"),
    "setup.py": ("python", "python"), "setup.cfg": ("python", "python"),
    "pipfile": ("python", "python"), "poetry.lock": ("python", "python"),
    "go.mod": ("go", "go"), "go.sum": ("go", "go"),
    "gemfile": ("ruby", "ruby"), "gemfile.lock": ("ruby", "ruby"),
    "rakefile": ("ruby", "ruby"), "pom.xml": ("java", "java"),
    "build.gradle": ("java", "java"), "composer.json": ("php", "php"),
    "tsconfig.json": ("ts", "js"), "jsconfig.json": ("js", "js"),
    "vite.config.js": ("js", "js"), "vite.config.ts": ("ts", "js"),
    "webpack.config.js": ("js", "js"), "rollup.config.js": ("js", "js"),
    "flake.nix": ("cube", "archive"), "shell.nix": ("cube", "archive"),
    ".gitignore": ("git", "git"), ".gitattributes": ("git", "git"),
    ".gitmodules": ("git", "git"), ".gitconfig": ("git", "git"),
    ".bashrc": ("shell", "terminal"), ".bash_profile": ("shell", "terminal"),
    ".bash_history": ("shell", "terminal"), ".bash_aliases": ("shell", "terminal"),
    ".profile": ("shell", "terminal"), ".zshrc": ("shell", "terminal"),
    ".zprofile": ("shell", "terminal"), ".zshenv": ("shell", "terminal"),
    ".zsh_history": ("shell", "terminal"), ".inputrc": ("shell", "terminal"),
    ".vimrc": ("vim", "code"), "init.vim": ("vim", "code"),
    "init.lua": ("lua", "code"), ".env": ("config", "config"),
    ".env.local": ("config", "config"), ".env.example": ("config", "config"),
    ".env.development": ("config", "config"), ".editorconfig": ("gear", "config"),
    ".prettierrc": ("gear", "config"), ".prettierrc.json": ("gear", "config"),
    ".eslintrc": ("gear", "config"), ".eslintrc.json": ("gear", "config"),
    ".dockerignore": ("docker", "docker"), ".npmrc": ("npm", "node"),
    ".nvmrc": ("node", "node"), "procfile": ("bolt", "archive"),
    "brewfile": ("home", "docs"), ".xinitrc": ("shell", "terminal"),
    ".xprofile": ("shell", "terminal"), "config.fish": ("fish", "terminal"),
    "fish_variables": ("fish", "terminal"), "termiiiinal.desktop": ("rocket", "code"),
    "authorized_keys": ("key", "lock"), "known_hosts": ("key", "lock"),
    "config": ("config", "config"), "passwd": ("lock", "lock"),
    "hosts": ("globe", "docs"), "hostname": ("globe", "docs"),
    "fstab": ("cube", "archive"),
}

# ext -> (ikona, kolor)
EXT_ICONS = {
    # języki
    "py": ("python", "python"), "pyi": ("python", "python"),
    "pyw": ("python", "python"), "ipynb": ("python", "python"),
    "js": ("js", "js"), "mjs": ("js", "js"), "cjs": ("js", "js"),
    "jsx": ("react", "react"), "ts": ("ts", "js"), "mts": ("ts", "js"),
    "cts": ("ts", "js"), "tsx": ("react", "react"),
    "html": ("html", "html"), "htm": ("html", "html"), "xhtml": ("html", "html"),
    "css": ("css", "css"), "scss": ("sass", "css"), "sass": ("sass", "css"),
    "less": ("less", "css"), "vue": ("vue", "react"), "svelte": ("code", "react"),
    "astro": ("rocket", "react"), "c": ("c", "code"), "h": ("code", "code"),
    "cpp": ("cpp", "code"), "cc": ("cpp", "code"), "cxx": ("cpp", "code"),
    "hpp": ("code", "code"), "hh": ("code", "code"), "hxx": ("code", "code"),
    "cs": ("code", "code"), "java": ("java", "java"), "kt": ("kotlin", "code"),
    "kts": ("kotlin", "code"), "scala": ("scala", "code"),
    "groovy": ("groovy", "code"), "rs": ("rust", "rust"), "go": ("go", "go"),
    "rb": ("ruby", "ruby"), "erb": ("ruby", "ruby"), "gemspec": ("ruby", "ruby"),
    "php": ("php", "php"), "swift": ("swift", "swift"), "lua": ("lua", "code"),
    "r": ("rlang", "code"), "dart": ("dart", "code"), "ex": ("elixir", "code"),
    "exs": ("elixir", "code"), "erl": ("erlang", "code"),
    "hs": ("haskell", "code"), "ml": ("ocaml", "code"), "mli": ("ocaml", "code"),
    "clj": ("clojure", "code"), "cljs": ("clojure", "code"),
    "zig": ("zig", "code"), "nim": ("code", "code"), "pl": ("perl", "code"),
    "pm": ("perl", "code"), "m": ("code", "code"), "mm": ("code", "code"),
    "fs": ("fsharp", "code"), "fsx": ("fsharp", "code"),
    "asm": ("chip", "binary"), "s": ("chip", "binary"), "sol": ("code", "code"),
    # powłoki
    "sh": ("shell", "terminal"), "bash": ("shell", "terminal"),
    "zsh": ("shell", "terminal"), "fish": ("fish", "terminal"),
    "ksh": ("shell", "terminal"), "csh": ("shell", "terminal"),
    "ps1": ("terminal", "terminal"), "bat": ("terminal", "terminal"),
    "cmd": ("terminal", "terminal"),
    # konfiguracja
    "json": ("json", "config"), "jsonc": ("json", "config"),
    "json5": ("json", "config"), "yaml": ("yaml", "config"),
    "yml": ("yaml", "config"), "toml": ("toml", "config"),
    "ini": ("config", "config"), "cfg": ("config", "config"),
    "conf": ("config", "config"), "properties": ("config", "config"),
    "env": ("config", "config"), "editorconfig": ("config", "config"),
    "xml": ("file_code", "config"), "plist": ("file_code", "config"),
    "lock": ("lock", "lock"), "desktop": ("config", "config"),
    "service": ("gear", "config"), "timer": ("clock", "config"),
    # dokumenty
    "md": ("markdown", "docs"), "markdown": ("markdown", "docs"),
    "mdx": ("markdown", "docs"), "rst": ("file_text", "docs"),
    "txt": ("file_text", "docs"), "text": ("file_text", "docs"),
    "adoc": ("file_text", "docs"), "log": ("file_text", "muted"),
    "doc": ("file_word", "docs"), "docx": ("file_word", "docs"),
    "odt": ("file_word", "docs"), "rtf": ("file_word", "docs"),
    "pdf": ("file_pdf", "pdf"),
    "ppt": ("file_powerpoint", "pdf"), "pptx": ("file_powerpoint", "pdf"),
    "odp": ("file_powerpoint", "pdf"), "csv": ("file_excel", "data"),
    "tsv": ("file_excel", "data"), "xls": ("file_excel", "data"),
    "xlsx": ("file_excel", "data"), "ods": ("file_excel", "data"),
    "tex": ("file_text", "docs"), "bib": ("book", "docs"),
    "ics": ("calendar", "docs"), "vcf": ("envelope", "docs"),
    # dane
    "sql": ("database", "data"), "db": ("database", "data"),
    "sqlite": ("database", "data"), "sqlite3": ("database", "data"),
    "mdb": ("database", "data"),
    # obrazy
    "png": ("file_image", "image"), "jpg": ("file_image", "image"),
    "jpeg": ("file_image", "image"), "gif": ("file_image", "image"),
    "webp": ("file_image", "image"), "bmp": ("file_image", "image"),
    "tiff": ("file_image", "image"), "tif": ("file_image", "image"),
    "ico": ("file_image", "image"), "heic": ("file_image", "image"),
    "avif": ("file_image", "image"), "svg": ("image", "image"),
    "psd": ("image", "image"), "xcf": ("image", "image"),
    "ai": ("image", "image"), "fig": ("image", "image"),
    "sketch": ("image", "image"), "raw": ("camera", "image"),
    # dźwięk / wideo
    "mp3": ("file_audio", "audio"), "wav": ("file_audio", "audio"),
    "flac": ("file_audio", "audio"), "ogg": ("file_audio", "audio"),
    "m4a": ("file_audio", "audio"), "aac": ("file_audio", "audio"),
    "opus": ("file_audio", "audio"), "mid": ("music", "audio"),
    "mp4": ("file_video", "video"), "mkv": ("file_video", "video"),
    "webm": ("file_video", "video"), "mov": ("file_video", "video"),
    "avi": ("file_video", "video"), "m4v": ("file_video", "video"),
    "flv": ("file_video", "video"),
    # archiwa / pakiety
    "zip": ("zip", "archive"), "tar": ("file_archive", "archive"),
    "gz": ("file_archive", "archive"), "tgz": ("file_archive", "archive"),
    "bz2": ("file_archive", "archive"), "xz": ("file_archive", "archive"),
    "7z": ("file_archive", "archive"), "rar": ("file_archive", "archive"),
    "zst": ("file_archive", "archive"), "lz4": ("file_archive", "archive"),
    "deb": ("archive", "archive"), "rpm": ("archive", "archive"),
    "pkg": ("archive", "archive"), "apk": ("archive", "archive"),
    "appimage": ("archive", "archive"), "msi": ("archive", "archive"),
    "iso": ("cube", "archive"), "img": ("cube", "archive"),
    # binarne / fonty / klucze
    "exe": ("microchip", "binary"), "bin": ("terminal", "binary"),
    "out": ("microchip", "binary"), "so": ("microchip", "binary"),
    "dll": ("microchip", "binary"), "dylib": ("microchip", "binary"),
    "o": ("chip", "binary"), "a": ("archive", "binary"),
    "pyc": ("python", "muted"), "pyo": ("python", "muted"),
    "class": ("java", "muted"), "wasm": ("chip", "binary"),
    "ttf": ("font", "docs"), "otf": ("font", "docs"),
    "woff": ("font", "docs"), "woff2": ("font", "docs"),
    "eot": ("font", "docs"),
    "pem": ("key", "lock"), "crt": ("certificate", "lock"),
    "cer": ("certificate", "lock"), "p12": ("key", "lock"),
    "pfx": ("key", "lock"), "key": ("key", "lock"),
    "pub": ("key", "lock"), "asc": ("file_text", "lock"),
    "sig": ("file_text", "lock"), "gpg": ("lock", "lock"),
    # pozostałe
    "patch": ("code", "code"), "diff": ("code", "code"),
    "torrent": ("link", "link"), "url": ("link", "link"),
    "webloc": ("link", "link"), "bak": ("clock", "muted"),
    "tmp": ("clock", "muted"), "swp": ("clock", "muted"),
}

COLOR_PALETTE_INDEX = {
    "code": 6, "python": 3, "js": 3, "rust": 3, "go": 6, "java": 3,
    "php": 5, "ruby": 1, "swift": 1, "html": 1, "css": 4, "git": 1,
    "docker": 4, "node": 2, "react": 6, "docs": 4, "config": 3,
    "image": 5, "archive": 3, "audio": 5, "video": 1, "pdf": 1,
    "data": 2, "binary": 2, "lock": 3, "terminal": 2, "link": 6,
}


def entry_icon(name: str, is_dir: bool, is_link: bool = False,
               has_children: bool = False):
    """Zwraca (klucz_ikony, klucz_koloru) dla wpisu."""
    lname = name.lower()
    if is_dir:
        spec = DIR_ICONS.get(lname)
        if spec is not None:
            return spec
        return ("folder_open" if has_children else "folder", "folder")
    if is_link:
        return ("link", "link")
    spec = NAME_ICONS.get(lname)
    if spec is None and lname.startswith(".env."):
        spec = ("config", "config")
    if spec is None:
        if "." in lname:
            ext = lname.rsplit(".", 1)[1]
            spec = EXT_ICONS.get(ext)
    if spec is None:
        spec = ("file_text" if name.startswith(".") else "file", "default")
    return spec


# ---------------------------------------------------------------------------
# Pomocnicze: szerokość, daty, rozmiary
# ---------------------------------------------------------------------------

@lru_cache(maxsize=16384)
def display_width(text: str) -> int:
    w = 0
    for ch in text:
        o = ord(ch)
        if 32 <= o < 127:
            w += 1
            continue
        if o < 32 or 0x7F <= o < 0xA0:
            continue
        cat = unicodedata.category(ch)
        if cat in ("Mn", "Me", "Cf"):
            continue
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            w += 2
        else:
            w += 1
    return w


def truncate_display(text: str, max_width: int) -> str:
    if max_width <= 0:
        return ""
    if display_width(text) <= max_width:
        return text
    if max_width == 1:
        return "…"
    out = []
    used = 0
    limit = max_width - 1
    for ch in text:
        w = display_width(ch)
        if used + w > limit:
            break
        out.append(ch)
        used += w
    return "".join(out) + "…"


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    value = float(n)
    for unit in ("kB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            if value < 10:
                return f"{value:.1f} {unit}".replace(".", ",")
            return f"{value:.0f} {unit}"
    return f"{n} B"


def plural_pl(n: int, one: str, few: str, many: str) -> str:
    if n == 1:
        return one
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return few
    return many


def pl_date(dt: datetime) -> str:
    return f"{WEEKDAYS[dt.weekday()]}, {dt.day} {MONTHS_GEN[dt.month - 1]} {dt.year}"


def mood_for(dt: datetime):
    h = dt.hour
    if 5 <= h < 10:
        return "sun", "poranek"
    if 10 <= h < 17:
        return "sun", "dzień"
    if 17 <= h < 21:
        return "cloud", "wieczór"
    return "moon", "noc"


def short_path(path: str) -> str:
    home = os.path.expanduser("~").rstrip("/")
    if path == home:
        return "~"
    if path.startswith(home + "/"):
        return "~" + path[len(home):]
    return path


# ---------------------------------------------------------------------------
# Skanowanie drzewa
# ---------------------------------------------------------------------------

@dataclass
class Node:
    name: str
    path: str
    is_dir: bool
    is_link: bool = False
    link_target: str = ""
    size: int = 0
    executable: bool = False
    icon_key: str = "file"
    color_key: str = "default"
    children: list = field(default_factory=list)
    error: str | None = None


class Scanner:
    def __init__(self, root: str, show_all: bool = False, max_depth: int | None = None,
                 max_entries: int = 250, max_nodes: int = 4000):
        self.root = os.path.abspath(root)
        self.show_all = show_all
        self.max_depth = max_depth
        self.max_entries = max(1, max_entries)
        self.max_nodes = max(1, max_nodes)
        self.nodes_count = 0
        self.dirs = 0
        self.files = 0
        self.total_size = 0
        self.skipped = 0
        self.truncated = 0
        self.skipped_names: list[str] = []

    def scan(self) -> Node:
        root_name = os.path.basename(self.root.rstrip(os.sep)) or self.root
        node = Node(name=root_name, path=self.root, is_dir=True,
                    icon_key="folder_open", color_key="folder")
        self._fill(node, depth=0)
        return node

    def _fill(self, node: Node, depth: int) -> None:
        if self.max_depth is not None and depth >= self.max_depth:
            return
        try:
            with os.scandir(node.path) as it:
                entries = list(it)
        except OSError as exc:
            node.error = exc.strerror or str(exc)
            return
        entries.sort(key=lambda e: (0 if e.is_dir(follow_symlinks=False) else 1,
                                    e.name.casefold()))
        shown = 0
        i = 0
        while i < len(entries):
            ent = entries[i]
            i += 1
            hidden = ent.name.startswith(".")
            heavy = ent.name in HEAVY_DIRS
            if not self.show_all and (hidden or heavy):
                self.skipped += 1
                if len(self.skipped_names) < 6 and ent.name not in self.skipped_names:
                    self.skipped_names.append(ent.name)
                continue
            if shown >= self.max_entries or self.nodes_count >= self.max_nodes:
                self.truncated += len(entries) - i + 1
                return
            try:
                st = ent.stat(follow_symlinks=False)
                is_link = ent.is_symlink()
                is_dir = ent.is_dir(follow_symlinks=False) and not is_link
            except OSError:
                continue
            name = ent.name
            if is_dir:
                self.nodes_count += 1
                self.dirs += 1
                shown += 1
                child = Node(name=name, path=ent.path, is_dir=True)
                self._fill(child, depth + 1)
                icon_key, color_key = entry_icon(name, True, has_children=bool(child.children))
                child.icon_key, child.color_key = icon_key, color_key
                node.children.append(child)
            else:
                self.nodes_count += 1
                self.files += 1
                shown += 1
                link_target = ""
                if is_link:
                    try:
                        link_target = os.readlink(ent.path)
                    except OSError:
                        link_target = ""
                size = st.st_size
                self.total_size += size
                executable = bool(st.st_mode & 0o111)
                icon_key, color_key = entry_icon(name, False, is_link=is_link)
                node.children.append(Node(
                    name=name, path=ent.path, is_dir=False, is_link=is_link,
                    link_target=link_target, size=size, executable=executable,
                    icon_key=icon_key, color_key=color_key,
                ))


# ---------------------------------------------------------------------------
# Git
# ---------------------------------------------------------------------------

def _find_git_root(root: str) -> str | None:
    """Szuka katalogu z .git w górę — bez uruchamiania gita."""
    path = os.path.abspath(root)
    while True:
        if os.path.exists(os.path.join(path, ".git")):
            return path
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def collect_git(root: str, enabled: bool = True):
    """Zwraca (gałąź, mapa_statusów, repo_root) albo (None, {}, None).

    Poza repozytorium nie uruchamia żadnego procesu (szybkie sprawdzenie
    obecności .git w górę). W repozytorium jedno wywołanie gita z --branch.
    """
    if not enabled:
        return None, {}, None
    repo_root = _find_git_root(root)
    if repo_root is None or shutil.which("git") is None:
        return None, {}, None
    try:
        out = subprocess.run(
            ["git", "-C", repo_root, "status", "--porcelain=v1",
             "--untracked-files=all", "--branch"],
            capture_output=True, text=True, timeout=3, check=False).stdout
        branch = ""
        status = {}
        for line in out.splitlines():
            if line.startswith("## "):
                info = line[3:]
                if info.startswith("No commits yet on "):
                    branch = info[len("No commits yet on "):].split("...")[0]
                elif info.startswith("HEAD (no branch)"):
                    branch = "HEAD"
                else:
                    branch = info.split("...")[0].split(" ")[0]
                continue
            if len(line) < 4:
                continue
            xy = line[:2]
            path = line[3:]
            if " -> " in path:
                path = path.split(" -> ")[-1]
            if path.startswith('"') and path.endswith('"'):
                path = path[1:-1]
            status[os.path.normpath(path)] = xy
        return branch or "HEAD", status, os.path.normpath(repo_root)
    except Exception:
        return None, {}, None


def git_badge(xy: str):
    if not xy:
        return "", None
    if xy == "??":
        return "??", "??"
    if xy == "!!":
        return "", None
    code = xy.strip()[:2]
    first = code[0] if code else ""
    return code, first or "M"


# ---------------------------------------------------------------------------
# Kolory ANSI / truecolor
# ---------------------------------------------------------------------------

def _mix(a, b, t: float):
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t)


def _lighten(c, t: float):
    return _mix(c, (1.0, 1.0, 1.0), t)


@lru_cache(maxsize=16384)
def _paint(text: str, rgb, bold: bool = False, color: bool = True) -> str:
    if not text:
        return ""
    if not color:
        return text
    prefix = "\x1b[1m" if bold else ""
    if rgb is None:
        return prefix + text + "\x1b[0m"
    r, g, b = (max(0, min(255, int(round(c * 255)))) for c in rgb)
    return f"{prefix}\x1b[38;2;{r};{g};{b}m{text}\x1b[0m"


@lru_cache(maxsize=2048)
def _gradient(text: str, c1, c2, color: bool = True, bold: bool = False) -> str:
    if not text:
        return ""
    if not color:
        return text
    prefix = "\x1b[1m" if bold else ""
    out = [prefix]
    n = max(1, len(text) - 1)
    last = None
    for i, ch in enumerate(text):
        c = _mix(c1, c2, i / n if len(text) > 1 else 0.0)
        r, g, b = (max(0, min(255, int(round(v * 255)))) for v in c)
        code = (r, g, b)
        if code != last:
            out.append(f"\x1b[38;2;{r};{g};{b}m")
            last = code
        out.append(ch)
    out.append("\x1b[0m")
    return "".join(out)


class Palette:
    def __init__(self, theme_name: str):
        t = resolve_theme(theme_name)
        self.bg = hex_to_rgb(t["bg"])
        self.fg = hex_to_rgb(t["fg"])
        self.pal = [hex_to_rgb(c) for c in t["palette"]]
        # Kontrast tekstu na tle min. ~4.5:1 (WCAG AA) — także dla metadanych.
        self.muted = _mix(self.fg, self.bg, 0.44)
        self.dim = _mix(self.fg, self.bg, 0.48)
        self.bg_mid = _mix(self.fg, self.bg, 0.64)
        self.accent = self.pal[6]
        self.accent2 = self.pal[5]
        self.green = self.pal[2]
        self.yellow = self.pal[3]
        self.red = self.pal[1]
        self.blue = self.pal[4]
        self.link_rgb = self.accent
        self.depth = [self.accent, self.accent2, self.blue,
                      self.green, self.yellow, self.red]

    def depth_color(self, depth: int):
        return self.depth[(max(1, depth) - 1) % len(self.depth)]

    def icon_rgb(self, color_key: str, depth_color, is_dir: bool):
        if color_key == "folder":
            return depth_color
        if color_key == "muted":
            return self.muted
        if color_key == "default":
            return self.fg
        idx = COLOR_PALETTE_INDEX.get(color_key, 6)
        return self.pal[idx]

    def git_rgb(self, code: str):
        return {
            "M": self.yellow, "A": self.green, "D": self.red,
            "R": self.accent2, "C": self.accent, "U": self.red,
            "?": self.accent, "T": self.accent2,
        }.get(code[:1], self.muted)


# ---------------------------------------------------------------------------
# Budowa wierszy
# ---------------------------------------------------------------------------

@dataclass
class Row:
    depth: int
    anc_last: list
    is_last: bool
    node: Node
    badge: str = ""


def flatten(node: Node, depth: int, anc_last: list, is_last: bool, rows: list,
            git_status: dict, repo_root):
    if depth > 0:
        badge = ""
        if git_status and repo_root and not node.is_dir and not node.is_link:
            rel = os.path.normpath(os.path.relpath(node.path, repo_root))
            badge, _code = git_badge(git_status.get(rel, ""))
        rows.append(Row(depth=depth, anc_last=list(anc_last), is_last=is_last,
                        node=node, badge=badge))
    if node.is_dir and node.children:
        count = len(node.children)
        for idx, child in enumerate(node.children):
            child_last = idx == count - 1
            flatten(child, depth + 1, anc_last + [is_last] if depth > 0 else [],
                    child_last, rows, git_status, repo_root)


def _segs_width(segs) -> int:
    return sum(display_width(s[0]) for s in segs)


def _fit_segs(segs, max_width: int):
    out = []
    used = 0
    for text, rgb, bold, grad in segs:
        w = display_width(text)
        if used + w <= max_width:
            out.append((text, rgb, bold, grad))
            used += w
            continue
        rem = max_width - used
        if rem > 0:
            t = truncate_display(text, rem)
            out.append((t, rgb, bold, grad))
        break
    return out


def _render_segs(segs, color: bool) -> str:
    parts = []
    for text, rgb, bold, grad in segs:
        if not text:
            continue
        if grad is not None:
            parts.append(_gradient(text, rgb, grad, color, bold))
        else:
            parts.append(_paint(text, rgb, bold, color))
    return "".join(parts)


def _seg(text: str, rgb=None, bold: bool = False, grad=None):
    return (text, rgb, bold, grad)


def _border_line(width: int, left: str, right: str, c1, c2, color: bool) -> str:
    inner = max(0, width - 2)
    if not color:
        return left + "─" * inner + right
    return (_paint(left, c1, color=True) + _gradient("─" * inner, c1, c2, True) +
            _paint(right, c2, color=True))


def _box_line(left, right, inner: int, pal: Palette, color: bool, side_rgb) -> str:
    lw = _segs_width(left)
    rw = _segs_width(right)
    if lw + rw + 1 > inner:
        right = _fit_segs(right, max(0, inner - 1))
        rw = _segs_width(right)
        left = _fit_segs(left, max(0, inner - rw - 1))
        lw = _segs_width(left)
    gap = max(1, inner - lw - rw)
    mid = _render_segs(left, color) + " " * gap + _render_segs(right, color)
    side = _paint("│", side_rgb, color=color)
    return side + " " + mid + " " + side


def shell_identity(user: str | None = None, host: str | None = None,
                   shell: str | None = None) -> tuple[str, str, str]:
    """Zwraca (użytkownik, host, nazwa_powłoki) — dane jak z promptu normalnego shella."""
    if not user:
        try:
            user = os.environ.get("USER") or os.environ.get("LOGNAME") or getpass.getuser()
        except Exception:
            user = os.environ.get("USER") or os.environ.get("LOGNAME") or "user"
    if not host:
        try:
            host = socket.gethostname().split(".")[0]
        except Exception:
            host = os.environ.get("HOSTNAME", "").split(".")[0] or "localhost"
    if shell is None:
        shell = os.path.basename((os.environ.get("SHELL") or "").rstrip("/"))
    else:
        shell = os.path.basename(shell.rstrip("/"))
    return user, host, shell


def _render_header(root_node: Node, scanner: Scanner, pal: Palette, color: bool,
                   layout_width: int, now: datetime, show_date: bool,
                   branch: str | None, status_count: int,
                   user: str = "", host: str = "", shell: str = "") -> list[str]:
    inner = layout_width - 4
    side_rgb = _mix(pal.accent, pal.accent2, 0.5)
    lines = [_border_line(layout_width, "╭", "╮", pal.accent, pal.accent2, color)]

    # Pasek nagłówka: to, co zwykle pokazuje prompt normalnego shella
    # (user@host, nazwa powłoki) + data. Dekoracyjny dopisek na końcu,
    # żeby w wąskim oknie najpierw skracała się ozdoba, a nie dane shella.
    l1_left = [
        _seg(nf_icon("rocket") + " ", pal.accent, True),
        _seg("TERMIIIINAL", pal.accent, True, pal.accent2),
    ]
    who = ""
    if user or host:
        who = user + ("@" + host if host else "")
    if who:
        l1_left.extend([
            _seg("  ·  ", pal.muted),
            _seg(who, pal.accent2, True),
        ])
    if shell:
        l1_left.extend([
            _seg("  ·  ", pal.muted),
            _seg(shell, pal.green, True),
        ])
    if layout_width >= 100:
        l1_left.append(_seg("  ·  drzewo katalogów", pal.muted))
    l1_right = []
    if show_date:
        l1_right = [
            _seg(nf_icon("calendar") + " ", pal.accent2),
            _seg(pl_date(now), pal.fg),
        ]
    lines.append(_box_line(l1_left, l1_right, inner, pal, color, side_rgb))

    root_disp = os.path.basename(scanner.root.rstrip(os.sep)) or scanner.root
    if os.path.normpath(scanner.root) == os.path.normpath(os.path.expanduser("~")):
        root_disp = "~"
    else:
        root_disp = root_disp + "/"
    l2_left = [
        _seg(nf_icon("folder_open") + " ", pal.accent, True),
        _seg(root_disp, pal.fg, True),
        _seg("  ·  " + short_path(scanner.root), pal.muted),
    ]
    l2_right = []
    if show_date:
        mood_icon, mood_txt = mood_for(now)
        l2_right = [
            _seg(nf_icon("clock") + " ", pal.accent),
            _seg(now.strftime("%H:%M:%S"), pal.fg),
            _seg("  ·  ", pal.bg_mid),
            _seg(nf_icon(mood_icon) + " ", pal.accent2),
            _seg(mood_txt, pal.muted),
        ]
    elif branch:
        l2_right = [
            _seg(nf_icon("branch") + " ", pal.green),
            _seg(branch, pal.green, True),
        ]
    lines.append(_box_line(l2_left, l2_right, inner, pal, color, side_rgb))
    lines.append(_border_line(layout_width, "╰", "╯", pal.accent2, pal.accent, color))
    return lines


def _render_root_line(root_node: Node, pal: Palette, color: bool,
                      layout_width: int, branch: str | None, status_count: int) -> str:
    root_name = root_node.name + "/"
    if os.path.normpath(root_node.path) == os.path.normpath(os.path.expanduser("~")):
        root_name = "~/"
    segs = [
        _seg(nf_icon("folder_open") + " ", pal.accent, True),
        _seg(root_name, pal.accent, True, pal.accent2),
    ]
    if branch:
        changes_word = plural_pl(status_count, "zmiana", "zmiany", "zmian")
        clean_word = "czysto" if status_count == 0 else f"{status_count} {changes_word}"
        segs.extend([
            _seg("   " + nf_icon("branch") + " ", pal.green),
            _seg(branch, pal.green, True),
            _seg("  ·  " + clean_word, pal.muted if status_count == 0 else pal.yellow),
        ])
    segs = _fit_segs(segs, layout_width)
    return _render_segs(segs, color)


def _render_row(row: Row, pal: Palette, color: bool, layout_width: int,
                icons: bool, meta_width: int, git_width: int, show_meta: bool,
                depth_colors: list) -> str:
    node = row.node
    depth = row.depth
    dcol = pal.depth_color(depth)

    # --- prefiks drzewa (prowadnice + gałąź) ---
    prefix_parts = []
    for lvl, was_last in enumerate(row.anc_last, start=1):
        if was_last:
            prefix_parts.append("    ")
        else:
            lvl_rgb = _mix(pal.depth_color(lvl), pal.bg, 0.55)
            prefix_parts.append(_paint("│   ", lvl_rgb, color=color))
    branch_txt = "╰── " if row.is_last else "├── "
    prefix_parts.append(_paint(branch_txt, dcol, color=color))
    prefix_styled = "".join(prefix_parts)
    prefix_w = 4 * depth

    # --- ikona ---
    icon_key = node.icon_key
    icon_rgb = pal.icon_rgb(node.color_key, dcol, node.is_dir)
    if icons:
        icon_styled = _paint(nf_icon(icon_key) + " ", icon_rgb,
                             bold=node.is_dir, color=color)
        icon_w = 2
    else:
        icon_styled = ""
        icon_w = 0

    # --- nazwa ---
    if node.is_dir:
        name_rgb = _lighten(icon_rgb, 0.12)
        name_bold = True
    else:
        name_rgb = pal.fg
        name_bold = False
        if node.name.startswith("."):
            name_rgb = pal.muted

    # --- przyrostki: * dla wykonywalnych, → cel dla dowiązań ---
    suffix_plain = ""
    if node.is_link and node.link_target:
        suffix_plain = " → " + node.link_target
    elif node.executable and not node.is_dir:
        suffix_plain = "*"
    suffix_w = display_width(suffix_plain)

    # --- prawa kolumna: git + rozmiar/liczba elementów ---
    badge = row.badge
    if node.is_dir:
        if node.error:
            meta_plain = "błąd"
        elif show_meta and node.children:
            meta_plain = f"{len(node.children)} elem."
        else:
            meta_plain = ""
    elif node.is_link:
        meta_plain = ""
    else:
        meta_plain = human_size(node.size) if show_meta else ""

    right_total = ((git_width + (1 if meta_width else 0)) if git_width else 0) + meta_width
    gap_min = 2

    # --- dopasowanie nazwy i celu dowiązania do szerokości ---
    avail_for_name_and_suffix = layout_width - prefix_w - icon_w - right_total - gap_min
    if suffix_w > 0 and avail_for_name_and_suffix - 6 < suffix_w:
        # najpierw skracamy cel dowiązania / zostawiamy samą gwiazdkę
        if node.is_link and node.link_target:
            max_target = max(0, avail_for_name_and_suffix - 6 - 3)
            if max_target <= 1:
                suffix_plain = ""
            else:
                suffix_plain = " → " + truncate_display(node.link_target, max_target)
            suffix_w = display_width(suffix_plain)
        elif suffix_w > 0 and avail_for_name_and_suffix < 7:
            suffix_plain = ""
            suffix_w = 0
    name_max = max(1, avail_for_name_and_suffix - suffix_w)
    name_disp = truncate_display(node.name, name_max)
    name_styled = _paint(name_disp, name_rgb, bold=name_bold, color=color)

    suffix_styled = ""
    if suffix_plain:
        if node.is_link and node.link_target:
            if suffix_plain.startswith(" → "):
                target_disp = suffix_plain[3:]
                suffix_styled = (_paint(" → ", pal.bg_mid, color=color) +
                                 _paint(target_disp, pal.link_rgb, color=color))
            else:
                suffix_styled = _paint(suffix_plain, pal.muted, color=color)
        else:
            suffix_styled = _paint(suffix_plain, pal.green, True, color=color)

    # --- prawa kolumna ---
    right_plain_w = 0
    right_styled = ""
    if git_width or (meta_width and meta_plain):
        badge_plain = badge or ""
        badge_col = badge_plain.ljust(git_width) if git_width else ""
        badge_code = badge_plain[:1]
        meta_col = meta_plain.rjust(meta_width) if meta_width else ""
        right_plain_w = display_width(badge_col) + (1 if (git_width and meta_width) else 0) + display_width(meta_col)
        parts = []
        if git_width:
            parts.append(_paint(badge_col, pal.git_rgb(badge_code) if badge_code else pal.muted, color=color))
        if git_width and meta_width:
            parts.append(" ")
        if meta_width:
            parts.append(_paint(meta_col, pal.dim, color=color))
        right_styled = "".join(parts)

    used_w = prefix_w + icon_w + display_width(name_disp) + suffix_w
    if right_plain_w:
        gap = max(1, layout_width - used_w - right_plain_w)
    else:
        gap = 0
    return (prefix_styled + icon_styled + name_styled + suffix_styled +
            " " * gap + right_styled)


def _render_footer(scanner: Scanner, pal: Palette, color: bool, layout_width: int,
                   show_hint: bool, interactive: bool = False) -> list[str]:
    dirs_word = plural_pl(scanner.dirs, "katalog", "katalogi", "katalogów")
    files_word = plural_pl(scanner.files, "plik", "pliki", "plików")
    segs = [
        _seg(nf_icon("magic") + " ", pal.accent2, True),
        _seg(str(scanner.dirs), pal.accent, True),
        _seg(" " + dirs_word, pal.fg),
        _seg("  ·  ", pal.bg_mid),
        _seg(str(scanner.files), pal.accent, True),
        _seg(" " + files_word, pal.fg),
        _seg("  ·  łącznie ", pal.muted),
        _seg(human_size(scanner.total_size), pal.green, True),
    ]
    if scanner.skipped:
        segs.extend([
            _seg("  ·  ukryto ", pal.bg_mid),
            _seg(str(scanner.skipped), pal.yellow, True),
            _seg(" (--all pokaże wszystko)", pal.muted),
        ])
    if scanner.truncated:
        segs.extend([
            _seg("  ·  pominięto ", pal.bg_mid),
            _seg(str(scanner.truncated), pal.yellow, True),
            _seg(" (limit)", pal.muted),
        ])
    segs = _fit_segs(segs, max(10, layout_width - 2))
    lines = ["", "  " + _render_segs(segs, color)]
    if interactive:
        hint = [
            _seg(nf_icon("terminal") + " ", pal.accent, True),
            _seg("Shell aktywny poniżej", pal.fg, True),
            _seg("  ·  ↑↓ wybór  ·  Enter wejdź/otwórz  ·  ←/Backspace w górę", pal.muted),
            _seg("  ·  wpisz = shell  ·  F6 przełącz", pal.muted),
        ]
        hint = _fit_segs(hint, max(10, layout_width - 2))
        lines.append("  " + _render_segs(hint, color))
    elif show_hint:
        hint = [
            _seg(nf_icon("terminal") + " ", pal.accent),
            _seg("Wpisz ", pal.muted),
            _seg("tree", pal.accent, True),
            _seg(", aby zobaczyć drzewo ponownie", pal.muted),
            _seg("  ·  ", pal.bg_mid),
            _seg("tree --all", pal.accent2),
            _seg("  ·  ", pal.bg_mid),
            _seg("tree -L 2", pal.accent2),
        ]
        hint = _fit_segs(hint, max(10, layout_width - 2))
        lines.append("  " + _render_segs(hint, color))
    return lines


def _render_breadcrumb(root: str, pal: Palette, color: bool, layout_width: int):
    """Klikalny breadcrumb: Dom › katalog › podkatalog   ...   ↑ W górę.

    Zwraca (tekst, regiony) gdzie region to (col_start, col_end, akcja, ścieżka).
    """
    home = os.path.expanduser("~").rstrip("/") or "/"
    rootn = os.path.abspath(root).rstrip("/") or "/"
    crumbs = []  # (etykieta, ścieżka, ikona)
    if rootn == home:
        crumbs = [("Dom", home, "home")]
    elif rootn.startswith(home + "/"):
        crumbs = [("Dom", home, "home")]
        acc = home
        for seg in [p for p in rootn[len(home) + 1:].split("/") if p]:
            acc = acc + "/" + seg
            crumbs.append((seg, acc, None))
    else:
        crumbs = [("/", "/", None)]
        acc = ""
        for seg in [p for p in rootn.split("/") if p]:
            acc = acc + "/" + seg
            crumbs.append((seg, acc, None))
    if len(crumbs) > 4:
        crumbs = crumbs[:1] + [("…", None, None)] + crumbs[-2:]
    parent = os.path.dirname(rootn)
    if parent == rootn:
        parent = None

    def build(max_label: int, show_up: bool):
        styled = []
        regions = []
        col = 0
        last = len(crumbs) - 1
        up_txt = nf_icon("arrow_up") + " W górę" if (show_up and parent) else ""
        up_w = display_width(up_txt)
        avail = layout_width - (up_w + 3 if up_w else 0)
        for i, (label, path, ic) in enumerate(crumbs):
            if i > 0:
                styled.append(_paint(" › ", pal.bg_mid, color=color))
                col += 3
            if path is None:
                styled.append(_paint("…", pal.muted, color=color))
                col += 1
                continue
            icon_txt = nf_icon(ic) + " " if ic else ""
            lbl = label if display_width(label) <= max_label else truncate_display(label, max_label)
            w = display_width(icon_txt) + display_width(lbl)
            if col + w > avail:
                room = avail - col - display_width(icon_txt)
                if room < 2:
                    return None
                lbl = truncate_display(label, room)
                w = display_width(icon_txt) + display_width(lbl)
                if col + w > avail:
                    return None
            current = i == last
            rgb = pal.fg if current else pal.accent
            styled.append(_paint(icon_txt + lbl, rgb, current, color))
            if not current:
                regions.append((col, col + w, "cd", path))
            col += w
        if up_txt:
            gap = max(1, layout_width - col - up_w)
            styled.append(" " * gap)
            x0 = col + gap
            styled.append(_paint(up_txt, pal.accent2, True, color))
            regions.append((x0, x0 + up_w, "cd", parent))
        return "".join(styled), regions

    for max_label in (16, 12, 9, 6, 4, 2):
        res = build(max_label, True)
        if res is not None:
            return res
    res = build(2, False)
    if res is not None:
        return res
    return _paint("…", pal.muted, color=color), []


# ---------------------------------------------------------------------------
# Publiczne API
# ---------------------------------------------------------------------------

def _render_scanned(*, scanner: Scanner, root: str, root_node: Node, rows: list,
                    branch, git_status, repo_root, pal: Palette, layout_width: int,
                    color: bool, icons: bool, show_meta: bool, show_date: bool,
                    now: datetime, interactive: bool, show_hint: bool,
                    with_regions: bool, shell_user: str, shell_host: str,
                    shell_name: str):
    # szerokości kolumn
    meta_width = 0
    if show_meta:
        for row in rows:
            n = row.node
            if n.is_dir:
                m = "błąd" if n.error else (f"{len(n.children)} elem." if n.children else "")
            elif n.is_link:
                m = ""
            else:
                m = human_size(n.size)
            meta_width = max(meta_width, display_width(m))
    git_width = 0
    for row in rows:
        if row.badge:
            git_width = max(git_width, display_width(row.badge))

    lines = _render_header(root_node, scanner, pal, color, layout_width, now,
                           show_date, branch, len(git_status),
                           shell_user, shell_host, shell_name)
    lines.append("")
    regions = []
    if interactive:
        crumb_line, crumb_regions = _render_breadcrumb(root, pal, color, layout_width)
        crumb_row = len(lines)
        for c0, c1, act, pay in crumb_regions:
            regions.append((crumb_row, c0, c1, act, pay))
        lines.append(crumb_line)
    lines.append(_render_root_line(root_node, pal, color, layout_width, branch,
                                   len(git_status)))
    if root_node.error:
        lines.append(_paint("  " + nf_icon("cross") + " ", pal.red, color=color) +
                     _paint(root_node.error, pal.red, color=color))
    for row in rows:
        line = _render_row(row, pal, color, layout_width, icons,
                           meta_width, git_width, show_meta, pal.depth)
        idx = len(lines)
        lines.append(line)
        if interactive:
            node = row.node
            is_dir_like = node.is_dir or (node.is_link and os.path.isdir(node.path))
            action = "cd" if is_dir_like else "open"
            regions.append((idx, 0, layout_width, action, node.path))
    lines.extend(_render_footer(scanner, pal, color, layout_width, show_hint,
                                interactive=interactive))
    if interactive:
        regions.append((len(lines) - 1, 0, layout_width, "shell", ""))
    text = "\n".join(lines) + "\n"
    if with_regions:
        return text, regions
    return text


def _resolve_shell_info(shell_user, shell_host, shell_name):
    if shell_user is None and shell_host is None and shell_name is None:
        return shell_identity()
    user = shell_user if shell_user is not None else shell_identity()[0]
    host = shell_host if shell_host is not None else shell_identity()[1]
    sh = shell_name if shell_name is not None else ""
    return user, host, os.path.basename(sh.rstrip("/"))


def render_tree(root: str = ".", *, show_all: bool = False, max_depth: int | None = None,
                icons: bool = True, show_meta: bool = True, color: bool = True,
                width: int = 100, theme: str = "neon", show_date: bool = True,
                git: bool = True, show_hint: bool = True, max_entries: int = 250,
                max_nodes: int = 4000, now: datetime | None = None,
                interactive: bool = False, with_regions: bool = False,
                shell_user: str | None = None, shell_host: str | None = None,
                shell_name: str | None = None):
    """Rysuje super fancy drzewo katalogów.

    Domyślnie zwraca tekst ANSI. Z `with_regions=True` zwraca (tekst, regiony),
    gdzie region = (wiersz, col_start, col_end, akcja, payload); akcje:
    "cd" (wejście do folderu), "open" (otwarcie pliku), "shell" (terminal).
    `shell_user`, `shell_host`, `shell_name` trafiają do paska nagłówka
    (domyślnie wyliczane z bieżącego środowiska, jak w normalnym shellu).
    """
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise FileNotFoundError(root)
    shell_user, shell_host, shell_name = _resolve_shell_info(
        shell_user, shell_host, shell_name)
    pal = Palette(theme)
    layout_width = max(20, int(width or 100))
    scanner = Scanner(root, show_all=show_all, max_depth=max_depth,
                      max_entries=max_entries, max_nodes=max_nodes)
    root_node = scanner.scan()
    branch, git_status, repo_root = collect_git(root, enabled=git)
    now = now or datetime.now()
    rows: list[Row] = []
    flatten(root_node, 0, [], True, rows, git_status, repo_root)
    return _render_scanned(
        scanner=scanner, root=root, root_node=root_node, rows=rows,
        branch=branch, git_status=git_status, repo_root=repo_root,
        pal=pal, layout_width=layout_width, color=color, icons=icons,
        show_meta=show_meta, show_date=show_date, now=now,
        interactive=interactive, show_hint=show_hint,
        with_regions=with_regions, shell_user=shell_user,
        shell_host=shell_host, shell_name=shell_name,
    )


def render_tree_adaptive(root: str = ".", max_lines: int = 30, *,
                         upper_depth: int = 3, **kwargs):
    """Jak render_tree, ale skanuje katalog RAZ i dobiera głębokość do max_lines.

    Zwraca (text, regions, depth) dla najgłębszej wersji mieszczącej się w
    max_lines (albo depth=0, jeśli nawet ona się nie mieści). Dzięki temu
    panel drzewa nie skanuje i nie renderuje katalogu kilka razy z rzędu.
    """
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise FileNotFoundError(root)
    show_all = kwargs.get("show_all", False)
    max_entries = kwargs.get("max_entries", 250)
    max_nodes = kwargs.get("max_nodes", 2500)
    icons = kwargs.get("icons", True)
    show_meta = kwargs.get("show_meta", True)
    color = kwargs.get("color", True)
    width = kwargs.get("width", 100)
    theme = kwargs.get("theme", "neon")
    show_date = kwargs.get("show_date", True)
    git = kwargs.get("git", True)
    show_hint = kwargs.get("show_hint", True)
    now = kwargs.get("now") or datetime.now()
    interactive = kwargs.get("interactive", False)
    with_regions = kwargs.get("with_regions", False)
    shell_user, shell_host, shell_name = _resolve_shell_info(
        kwargs.get("shell_user"), kwargs.get("shell_host"), kwargs.get("shell_name"))

    upper = max(0, int(upper_depth))
    pal = Palette(theme)
    layout_width = max(20, int(width or 100))
    scanner = Scanner(root, show_all=show_all, max_depth=upper,
                      max_entries=max_entries, max_nodes=max_nodes)
    root_node = scanner.scan()
    branch, git_status, repo_root = collect_git(root, enabled=git)
    all_rows: list[Row] = []
    flatten(root_node, 0, [], True, all_rows, git_status, repo_root)

    # Policz linie bez renderowania: nagłówek (4) + puste + breadcrumb +
    # root + błąd roota + wiersze + stopka. Wybierz najgłębszą pasującą wersję.
    footer_lines = 2 + (1 if (interactive or show_hint) else 0)
    fixed = (4 + 1 + (1 if interactive else 0) + 1
             + (1 if root_node.error else 0) + footer_lines)
    by_depth = {}
    for d in range(upper + 1):
        by_depth[d] = 0
    for row in all_rows:
        if 0 <= row.depth <= upper:
            by_depth[row.depth] += 1
    chosen_depth = 0
    running = 0
    for d in range(1, upper + 1):
        running += by_depth[d]
        if fixed + running <= max_lines:
            chosen_depth = d
    rows = all_rows if chosen_depth == upper else [
        r for r in all_rows if r.depth <= chosen_depth]
    result = _render_scanned(
        scanner=scanner, root=root, root_node=root_node, rows=rows,
        branch=branch, git_status=git_status, repo_root=repo_root,
        pal=pal, layout_width=layout_width, color=color, icons=icons,
        show_meta=show_meta, show_date=show_date, now=now,
        interactive=interactive, show_hint=show_hint,
        with_regions=with_regions, shell_user=shell_user,
        shell_host=shell_host, shell_name=shell_name,
    )
    return result + (chosen_depth,) if with_regions else (result, chosen_depth)


# ---------------------------------------------------------------------------
# CLI (`tree` / `termiiiinal-tree`)
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tree",
        description="Termiiiinal — super fancy drzewo katalogów w terminalu.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Przykłady:\n"
            "  tree                    # drzewo bieżącego katalogu\n"
            "  tree -L 2 ~/projekty    # maksymalna głębokość 2\n"
            "  tree --all              # pokaż ukryte pliki i ciężkie katalogi\n"
            "  tree --watch            # odświeżaj na żywo\n"
        ),
    )
    p.add_argument("path", nargs="?", default=".", help="katalog do pokazania (domyślnie: .)")
    p.add_argument("-a", "--all", action="store_true",
                   help="pokaż ukryte pliki i ciężkie katalogi (.git, node_modules…)")
    p.add_argument("-L", "--depth", type=int, metavar="N",
                   help="maksymalna głębokość drzewa")
    p.add_argument("--no-icons", action="store_true", help="bez ikon Nerd Font")
    p.add_argument("--no-size", action="store_true",
                   help="bez rozmiarów plików i liczników katalogów")
    p.add_argument("--no-date", action="store_true", help="bez daty i godziny w nagłówku")
    p.add_argument("--no-git", action="store_true", help="nie odpytuj gita")
    p.add_argument("--no-hint", action="store_true", help="bez podpowiedzi na dole")
    p.add_argument("--no-color", action="store_true", help="bez kolorów ANSI")
    p.add_argument("--color", choices=["auto", "always", "never"], default="auto",
                   help="kolorowanie: auto (domyślnie), always, never")
    p.add_argument("--theme", choices=THEME_ORDER,
                   default=os.environ.get("TERMIIIINAL_THEME", "neon"),
                   help="motyw kolorystyczny (domyślnie z TERMIIIINAL_THEME lub neon)")
    p.add_argument("--watch", action="store_true", help="odświeżaj drzewo na żywo")
    p.add_argument("--static", "--no-tui", dest="static", action="store_true",
                   help="wypisz drzewo statycznie (nie otwieraj klikalnego widoku)")
    p.add_argument("--version", action="version", version=f"Termiiiinal tree {VERSION}")
    return p


def _resolve_color(args) -> bool:
    if args.no_color or args.color == "never" or os.environ.get("NO_COLOR"):
        return False
    if args.color == "always":
        return True
    return sys.stdout.isatty()


def _terminal_width() -> int:
    try:
        cols = shutil.get_terminal_size((100, 30)).columns
    except Exception:
        cols = 100
    return max(20, cols)


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = os.path.abspath(args.path or ".")
    if not os.path.isdir(root):
        sys.stderr.write(f"tree: nie ma takiego katalogu: {args.path}\n")
        return 1
    if args.theme not in THEME_ORDER:
        args.theme = "neon"
    # Wewnątrz Termiiiinala `tree` otwiera klikalny widok drzewa w terminalu.
    if (not args.watch and not args.static
            and os.environ.get("TERMIIIINAL_TUI") == "1"
            and os.environ.get("TERM_PROGRAM") == "Termiiiinal"
            and sys.stdout.isatty()):
        payload_obj = {"root": root, "all": bool(args.all), "depth": args.depth}
        payload = base64.urlsafe_b64encode(
            json.dumps(payload_obj).encode("utf-8")).decode("ascii").rstrip("=")
        sys.stdout.write(f"\x1b]7788;{payload}\x07")
        sys.stdout.flush()
        return 0
    max_depth = args.depth
    if max_depth is not None:
        max_depth = max(0, max_depth)
    color = _resolve_color(args)

    def draw(width: int, live: bool = False) -> str:
        text = render_tree(
            root, show_all=args.all, max_depth=max_depth,
            icons=not args.no_icons, show_meta=not args.no_size,
            color=color, width=width, theme=args.theme,
            show_date=not args.no_date, git=not args.no_git,
            show_hint=not args.no_hint,
        )
        if live:
            text += _paint("  ● live — Ctrl+C aby zakończyć\n", Palette(args.theme).green,
                           True, color)
        return text

    if not args.watch:
        sys.stdout.write(draw(_terminal_width()))
        sys.stdout.flush()
        return 0

    try:
        last = None
        while True:
            text = draw(_terminal_width(), live=True)
            if text != last:
                sys.stdout.write("\x1b[2J\x1b[H" + text)
                sys.stdout.flush()
                last = text
            time.sleep(0.4)
    except KeyboardInterrupt:
        sys.stdout.write("\n")
        sys.stdout.flush()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
