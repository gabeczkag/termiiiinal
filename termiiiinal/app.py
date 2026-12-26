"""Termiiiinal — punkt wejścia aplikacji GTK4 (terminal + drzewo, bez UI GTK)."""
from __future__ import annotations

import argparse
import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gio, GLib, Gtk, PangoCairo  # noqa: E402

from . import APP_ID, APP_NAME, VERSION  # noqa: E402
from .config import DEFAULTS, is_first_run, load_config, save_config  # noqa: E402
from .opencode import sync_opencode_integration  # noqa: E402
from .themes import THEME_ORDER, THEMES  # noqa: E402
from .window import TermiiiinalWindow  # noqa: E402

PREFERRED_FONTS = [
    "MesloLGS Nerd Font Mono",
    "MesloLGS Nerd Font",
    "MesloLGDZ Nerd Font Mono",
    "JetBrainsMono Nerd Font Mono",
    "FantasqueSansM Nerd Font Mono",
    "Hack",
    "DejaVu Sans Mono",
    "Noto Sans Mono",
    "monospace",
]


def choose_font_family(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    try:
        fm = PangoCairo.FontMap.get_default()
        available = {f.get_name() for f in fm.list_families()}
        for name in PREFERRED_FONTS:
            if name in available:
                return name
    except Exception:
        pass
    return "monospace"


class TermiiiinalApp(Gtk.Application):
    def __init__(self, opts, config: dict | None = None, first_run: bool = False):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.opts = opts
        self.config = dict(config or DEFAULTS)
        self.first_run = bool(first_run)
        self.theme_name = (opts.theme if opts.theme in THEMES
                           else self.config.get("theme", "neon"))
        self.font_family = opts.font or "monospace"
        self.windows: list[TermiiiinalWindow] = []
        self._pending_config_request = self.first_run or bool(
            getattr(opts, "configure", False))

    def do_startup(self):
        Gtk.Application.do_startup(self)
        settings = Gtk.Settings.get_default()
        if settings is not None:
            try:
                settings.set_property("gtk-interface-color-scheme",
                                      Gtk.InterfaceColorScheme.DARK)
            except Exception:
                pass
        self.font_family = choose_font_family(self.opts.font)
        try:
            Gtk.Window.set_default_icon_name("termiiiinal")
        except Exception:
            pass
        if not self.first_run:
            self._sync_opencode(self.theme_name)

    @staticmethod
    def _sync_opencode(theme_name: str) -> None:
        """Trzyma motyw/plugin OpenCode w zgodzie z Termiiiinalem (best effort)."""
        try:
            sync_opencode_integration(theme_name)
        except Exception:
            pass

    def do_activate(self):
        if not self.windows:
            self.open_new_window()
        else:
            self.windows[0].present()

    def open_new_window(self, cwd=None) -> TermiiiinalWindow:
        show_config = self._pending_config_request
        self._pending_config_request = False
        if not self.first_run:
            self._sync_opencode(self.theme_name)
        win = TermiiiinalWindow(self, self.opts, cwd=cwd,
                                show_config=show_config)
        self.windows.append(win)
        win.present()
        return win

    def remove_window(self, win: TermiiiinalWindow) -> None:
        if win in self.windows:
            self.windows.remove(win)
        if not self.windows:
            self.quit()

    # ------------------------------------------------------------ motywy/config
    def set_theme(self, name: str) -> None:
        """Zmienia motyw w locie (bez zapisu — używane też do podglądu)."""
        if name not in THEMES:
            return
        self.theme_name = name
        for win in list(self.windows):
            win.apply_theme(name)

    def persist_config(self, **changes) -> dict:
        cfg = dict(self.config)
        cfg.update(changes)
        cfg["configured"] = True
        self.config = save_config(cfg)
        self.first_run = False
        self.opts.theme = self.theme_name
        # Zmiana motywu w Termiiiinalu przełącza też motyw OpenCode (na żywo,
        # jeśli opencode działa — cli.json jest przeładowywany).
        self._sync_opencode(self.theme_name)
        return self.config

    def apply_theme_and_save(self, name: str) -> None:
        if name not in THEMES:
            return
        self.set_theme(name)
        self.persist_config(theme=name)

    def cycle_theme(self, step: int = 1) -> None:
        try:
            idx = THEME_ORDER.index(self.theme_name)
        except ValueError:
            idx = 0
        self.apply_theme_and_save(THEME_ORDER[(idx + step) % len(THEME_ORDER)])

    def apply_config_to_defaults(self, values: dict) -> None:
        """Po zapisie kreatora: nowe okna dziedziczą wybrane ustawienia."""
        try:
            self.opts.font_size = float(values.get("font_size", self.opts.font_size))
        except (TypeError, ValueError):
            pass
        self.opts.shell = values.get("shell") or None
        self.opts.no_tree = values.get("layout", "split") == "plain"
        self.opts.theme = self.theme_name


def build_parser(cfg: dict | None = None, first_run: bool = False) -> argparse.ArgumentParser:
    cfg = cfg or dict(DEFAULTS)
    env_theme = os.environ.get("TERMIIIINAL_THEME")
    if env_theme in THEMES:
        theme_default = env_theme
    else:
        theme_default = cfg.get("theme") if cfg.get("theme") in THEMES else "neon"
    font_default = float(cfg.get("font_size", 13.0))
    try:
        env_font = os.environ.get("TERMIIIINAL_FONT_SIZE")
        if env_font:
            font_default = float(env_font)
    except (TypeError, ValueError):
        pass
    shell_default = cfg.get("shell") or None
    no_tree_default = cfg.get("layout", "split") == "plain"

    p = argparse.ArgumentParser(
        prog="termiiiinal",
        description="Termiiiinal — natywny terminal (GTK4 + PTY + VT100/xterm) "
                    "z klikalnym drzewem i shellem w terminalu. Bez UI GTK.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Przykłady:\n"
            "  termiiiinal                        # drzewo + shell (motyw z konfiguracji)\n"
            "  termiiiinal --theme matrix         # motyw Matrix\n"
            "  termiiiinal --no-tree              # tylko terminal pełnoekranowy\n"
            "  termiiiinal --configure            # kreator konfiguracji\n"
            "  termiiiinal -e fish -c 'ls; sleep 3'\n"
            "\nW terminalu:  tree  ·  motywy  ·  konfiguracja\n"
        ),
    )
    p.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    p.add_argument("--theme", choices=THEME_ORDER, default=theme_default,
                   help="motyw kolorystyczny (domyślnie z konfiguracji lub neon)")
    p.add_argument("--font-size", type=float, metavar="PT", default=font_default,
                   help="rozmiar czcionki w punktach (domyślnie 13)")
    p.add_argument("--font", metavar="RODZINA",
                   help="rodzina czcionki (domyślnie automatycznie wybierana Nerd Font)")
    p.add_argument("--shell", metavar="ŚCIEŻKA", default=shell_default,
                   help="powłoka do uruchomienia (domyślnie $SHELL / konfiguracja)")
    p.add_argument("-d", "--working-directory", metavar="KATALOG",
                   help="katalog startowy (domyślnie bieżący katalog)")
    p.add_argument("-e", "--command", nargs=argparse.REMAINDER, metavar="CMD",
                   help="uruchom polecenie zamiast powłoki")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--tree", dest="no_tree", action="store_false",
                   help="drzewo + shell (domyślny układ z konfiguracji)")
    g.add_argument("--no-tree", dest="no_tree", action="store_true",
                   help="zwykły terminal pełnoekranowy (bez panelu drzewa)")
    p.set_defaults(no_tree=no_tree_default)
    p.add_argument("--configure", action="store_true",
                   help="otwórz kreator konfiguracji przy starcie")
    return p


def main(argv=None) -> int:
    cfg = load_config()
    first_run = is_first_run(cfg)
    parser = build_parser(cfg, first_run)
    args = parser.parse_args(argv)
    if args.command is not None and len(args.command) == 0:
        parser.error("-e/--command wymaga podania polecenia")
    if args.theme not in THEMES:
        args.theme = "neon"
    args.font_size = max(7.0, min(32.0, float(args.font_size)))

    GLib.set_prgname("termiiiinal")
    GLib.set_application_name(APP_NAME)

    app = TermiiiinalApp(args, cfg, first_run)
    try:
        return app.run([sys.argv[0]])
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
