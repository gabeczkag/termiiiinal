"""Termiiiinal — okno: klikalne drzewo w terminalu + stale aktywny shell."""
from __future__ import annotations

import base64
import json
import os
import shlex
import subprocess
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_NAME
from .fancytree import render_tree_adaptive, shell_identity  # noqa: E402
from .opencode import sync_opencode_integration  # noqa: E402
from .pty_session import PtySession  # noqa: E402
from .setupui import (  # noqa: E402
    FIELDS, available_shells, cycle_value, render_config_screen, render_theme_screen,
)
from .themes import THEME_ORDER, THEMES, hex_to_rgb, resolve_theme  # noqa: E402
from .vt import DEFAULT_ATTR, Row, Terminal, char_width  # noqa: E402
from .widget import TerminalWidget  # noqa: E402

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN_DIR = os.path.join(ROOT_DIR, "bin")


def _parse_tree_ansi_lines(lines: list[str], cols: int, rows_n: int) -> list[Row]:
    """Szybko zamienia linie ANSI drzewa (tylko SGR truecolor/bold) na wiersze.

    Pomija pełny parser VT — drzewo generujemy same, więc szkoda czasu na
    przepuszczanie tysięcy znaków przez maszynę stanów terminala.
    """
    rows = [Row(cols) for _ in range(rows_n)]
    attr_cache: dict = {}
    default_attr = DEFAULT_ATTR
    for r, line in enumerate(lines[:rows_n]):
        row = rows[r]
        text = row.text
        width = row.width
        attr_col = row.attr
        fg = None
        bold = False
        attr = default_attr
        col = 0
        i = 0
        n = len(line)
        while i < n:
            if line[i] == "\x1b":
                if i + 1 >= n or line[i + 1] != "[":
                    i += 1
                    continue
                j = line.find("m", i + 2)
                if j < 0:
                    break
                code = line[i + 2:j]
                if code == "0":
                    fg = None
                    bold = False
                    attr = default_attr
                elif code == "1":
                    bold = True
                    attr = (fg, None, 1)
                elif code.startswith("38;2;"):
                    parts = code.split(";")
                    if len(parts) >= 5:
                        try:
                            fg = (int(parts[2]), int(parts[3]), int(parts[4]))
                        except ValueError:
                            pass
                        key = (fg, bold)
                        attr = attr_cache.get(key)
                        if attr is None:
                            attr = (fg, None, 1 if bold else 0)
                            attr_cache[key] = attr
                elif code == "22":
                    bold = False
                    attr = (fg, None, 0)
                elif code == "39":
                    fg = None
                    attr = (None, None, 1 if bold else 0)
                i = j + 1
                continue
            j = line.find("\x1b", i)
            if j < 0:
                j = n
            seg = line[i:j]
            if seg.isascii():
                take = min(len(seg), cols - col)
                if take > 0:
                    text[col:col + take] = list(seg[:take])
                    width[col:col + take] = [1] * take
                    attr_col[col:col + take] = [attr] * take
                    col += take
            else:
                for ch in seg:
                    w = char_width(ch)
                    if w == 0:
                        if col > 0:
                            text[col - 1] += ch
                        continue
                    if col + w > cols:
                        break
                    text[col] = ch
                    width[col] = w
                    attr_col[col] = attr
                    if w == 2 and col + 1 < cols:
                        text[col + 1] = ""
                        width[col + 1] = 0
                        attr_col[col + 1] = attr
                    col += w
            i = j
    return rows


class TermiiiinalWindow(Gtk.ApplicationWindow):
    """Okno z dwoma panelami w jednym terminalu:

    - góra: klikalne i sterowane klawiaturą drzewo katalogów (rysowane w buforze),
    - dół:  stale działający shell (PTY) w obszarze przewijania poniżej drzewa.

    Fokus przełącza się między drzewem a shellem: Tab / F6 / kliknięcie panelu
    shella. W trybie drzewa można chodzić strzałkami, Enter wejść/otworzyć,
    ←/Backspace wrócić wyżej, a wpisanie litery automatycznie przełącza do
    shella i przekazuje znak.
    """

    def __init__(self, app, opts, cwd: str | None = None, show_config: bool = False):
        super().__init__(application=app)
        self.app = app
        self.opts = opts
        self._closed = False
        self._session_started = False
        self._first_map_done = False
        self._pending_tree_request = False
        self._pending_overlay_request = False
        self._relayout_pending = False
        self._overlay = None
        self._restoring_overlay = False
        self._show_config_on_start = bool(show_config)
        self.theme_name = app.theme_name
        if not getattr(app, "first_run", False):
            try:
                sync_opencode_integration(self.theme_name)
            except Exception:
                pass

        self.set_title(APP_NAME)
        self.set_default_size(1240, 1000)
        self.set_size_request(420, 260)

        # ---------------- proces / powłoka ----------------
        if opts.command:
            argv = list(opts.command)
            shell_path = opts.shell or os.environ.get("SHELL") or self._detect_shell()
        else:
            shell_path = opts.shell or self._detect_shell()
            argv = [shell_path]
        self._argv = argv
        self._shell_path = shell_path
        self._shell_user, self._shell_host, _ = shell_identity(shell=shell_path)
        self._env = {
            "SHELL": shell_path,
            "TERMIIIINAL_SHELL": shell_path,
            "PATH": BIN_DIR + os.pathsep + os.environ.get("PATH", ""),
            "TERMIIIINAL_THEME": app.theme_name,
            "TERMIIIINAL_TUI": "1",
        }

        start_cwd = cwd or opts.working_directory or os.getcwd()
        if not os.path.isdir(start_cwd):
            start_cwd = os.path.expanduser("~")
        self._start_cwd = start_cwd
        self._tree_root = start_cwd
        self._tree_show_all = False
        self._tree_depth_limit = None
        self._tree_enabled = not opts.command and not opts.no_tree
        self._focus = "tree" if self._tree_enabled else "shell"
        self._tree_sync_pending = False
        self._tree_h = 0
        self._shell_h = 0
        self._tree_regions = []
        self._tree_rows = []
        self._selected_index = None
        self._selected_path = None
        self._alt_active = False

        self._saw_pty_output = False
        self._last_pty_time = 0.0
        self._session_start_time = 0.0
        self._clean_timer = None
        self._clean_done = False

        # ---------------- terminal ----------------
        self.term = Terminal(80, 24)
        self.session = PtySession(
            argv, cwd=start_cwd, env=self._env,
            cols=self.term.cols, rows=self.term.rows,
            on_data=self._on_pty_data, on_exit=self._on_pty_exit,
        )
        self.widget = TerminalWidget(
            self.term, self.session,
            theme_name=app.theme_name,
            font_family=app.font_family,
            font_size=opts.font_size,
        )
        self.widget.window_ref = self
        self.widget.on_grid_resized = self._on_grid_resized
        self.widget.on_font_changed = self._on_font_changed

        self.term.on_bell = self._on_bell
        self.term.on_title = self._on_title
        self.term.on_osc52 = self.widget.set_clipboard_text
        self.term.on_tree_request = self._on_tree_request
        self.term.on_theme_set = self._on_theme_set
        self.term.on_theme_picker = self._on_theme_picker_request
        self.term.on_config_request = self._on_config_request
        self._apply_term_theme()

        # Jedyne dziecko okna to terminal — żadnych pasków, paneli ani przycisków.
        self.set_child(self.widget)
        self.connect("close-request", self._on_close_request)
        self.connect("map", self._on_map)

    # -------------------------------------------------------------- pomocnicze
    @staticmethod
    def _detect_shell() -> str:
        sh = os.environ.get("SHELL")
        if sh and os.path.exists(sh):
            return sh
        for cand in ("/usr/bin/fish", "/bin/bash", "/bin/zsh", "/bin/sh"):
            if os.path.exists(cand):
                return cand
        return "/bin/sh"

    def _apply_term_theme(self) -> None:
        t = resolve_theme(self.theme_name)
        rgb = lambda key: tuple(round(c * 255) for c in hex_to_rgb(t[key]))
        self.term.set_theme_colors(rgb("fg"), rgb("bg"), rgb("cursor"))
        self.term.set_theme_palette(
            [tuple(round(c * 255) for c in hex_to_rgb(col)) for col in t["palette"]])

    def _theme_palette(self):
        t = resolve_theme(self.theme_name)
        return [hex_to_rgb(c) for c in t["palette"]]

    def _quote_path(self, path: str) -> str:
        shell_name = os.path.basename(self._argv[0]) if self._argv else ""
        if "fish" in shell_name:
            return "'" + path.replace("\\", "\\\\").replace("'", "\\'") + "'"
        return shlex.quote(path)

    def _open_file(self, path: str) -> bool:
        try:
            uri = Gio.File.new_for_path(path).get_uri()
            Gio.AppInfo.launch_default_for_uri(uri, None)
            return True
        except Exception:
            pass
        try:
            subprocess.Popen(
                ["xdg-open", path],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True,
            )
            return True
        except Exception:
            return False

    def _shell_cwd(self):
        pid = self.session.pid
        if pid is None:
            return None
        try:
            return os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            return None

    def _shell_at_prompt(self) -> bool:
        if self.session is None or self.session.fd is None or self.term.alt_active:
            return False
        try:
            return os.tcgetpgrp(self.session.fd) == self.session.pid
        except OSError:
            return False

    def _compute_split(self) -> None:
        rows = self.term.rows
        if not self._tree_enabled:
            self._tree_h = 0
            self._shell_h = rows
            return
        if rows < 12:
            shell_h = max(2, min(4, rows // 3))
        else:
            shell_h = max(4, min(10, rows // 5))
        self._shell_h = min(shell_h, max(1, rows - 1))
        self._tree_h = max(1, rows - self._shell_h)

    # ------------------------------------------------------------- zdarzenia PTY
    def _on_pty_data(self, text: str) -> None:
        if (self._closed or self._pending_tree_request
                or self._pending_overlay_request or self._overlay is not None):
            return
        self._saw_pty_output = True
        self._last_pty_time = time.monotonic()
        try:
            self.term.feed(text)
        except Exception as exc:  # noqa: BLE001
            self.term.feed(f"\r\n[termiiiinal] błąd parsera: {exc}\r\n")
        responses = self.term.take_responses()
        if responses:
            self.session.write(responses)
        self.widget.on_term_update()

        alt = self.term.alt_active
        if alt != self._alt_active:
            self._alt_active = alt
            if not self._tree_enabled:
                return
            if alt:
                # pełnoekranowa aplikacja (vim, less…): drzewo znika, klawisze do niej
                self._focus = "shell"
                self.widget.set_tree_mode(False)
            else:
                # powrót z ekranu alternatywnego: przywróć nakładkę drzewa
                self._render_tree_pane(reset_selection=False)
                self._apply_split_region()
                self._set_focus("shell", sync=False)

    def _on_pty_exit(self, code: int, sig: int) -> None:
        if not self._closed:
            self.close()

    def _on_bell(self) -> None:
        try:
            display = self.get_display()
            if display is not None:
                display.beep()
        except Exception:
            pass

    def _on_title(self, title: str) -> None:
        if self._closed:
            return
        self.set_title(title if title else APP_NAME)

    # ------------------------------------------------------- drzewo: renderowanie
    def _apply_split_region(self) -> None:
        rows = self.term.rows
        p = self.term.primary
        if self._tree_enabled:
            top = min(self._tree_h, max(0, rows - 1))
            p.scroll_top = top
            p.scroll_bottom = rows - 1
            if not self._session_started:
                p.cy = top
                p.cx = 0
                p.wrapnext = False
            elif p.cy < top:
                p.cy = top
                p.cx = 0
                p.wrapnext = False
        else:
            p.scroll_top = 0
            p.scroll_bottom = rows - 1

    def _render_tree_pane(self, select_path: str | None = None,
                          reset_selection: bool = False) -> None:
        if not self._tree_enabled or self._closed:
            return
        self._compute_split()
        cols = self.term.cols
        rows = self.term.rows
        tree_h = self._tree_h
        root = self._tree_root

        upper = self._tree_depth_limit if self._tree_depth_limit is not None else 3
        try:
            upper = max(0, min(int(upper), 8))
        except Exception:
            upper = 3
        try:
            text, regions, _depth = render_tree_adaptive(
                root, tree_h, upper_depth=upper,
                show_all=self._tree_show_all,
                color=True, width=cols, theme=self.app.theme_name,
                show_date=True, interactive=True, with_regions=True,
                max_entries=250, max_nodes=2500,
                shell_user=self._shell_user, shell_host=self._shell_host,
                shell_name=os.path.basename(self._shell_path.rstrip("/")),
            )
        except Exception:
            return
        lines = text.splitlines()
        if len(lines) > tree_h:
            lines = lines[:tree_h]
            regions = [r for r in regions if r[0] < len(lines)]

        # Bezpośrednio do wierszy terminala — bez przepuszczania ANSI przez parser VT.
        trows = _parse_tree_ansi_lines(lines, cols, tree_h)
        if len(lines) < tree_h and tree_h >= 1:
            # gradientowy separator w wolnym wierszu na dole panelu drzewa
            pal = self._theme_palette()
            c1, c2, c3 = pal[6], pal[5], pal[4]
            rule = trows[tree_h - 1]
            n = max(1, cols - 1)
            for c in range(cols):
                t = c / n
                if t < 0.5:
                    a, b, k = c1, c2, t * 2.0
                else:
                    a, b, k = c2, c3, (t - 0.5) * 2.0
                rgb = tuple(int(round((a[i] + (b[i] - a[i]) * k) * 255)) for i in range(3))
                rule.text[c] = "─"
                rule.width[c] = 1
                rule.attr[c] = (rgb, None, 0)
            rule.wrapped = False

        primary = self.term.primary
        for r in range(tree_h):
            primary.rows[r] = trows[r]

        regions = [r for r in regions if r[0] < tree_h]
        prefix = root if root.endswith(os.sep) else root + os.sep
        tree_rows = []
        for r in regions:
            if r[3] not in ("cd", "open") or not r[4]:
                continue
            pth = os.path.abspath(r[4])
            if pth == root:
                continue
            if root == os.sep or pth.startswith(prefix):
                tree_rows.append(r)
        tree_rows.sort(key=lambda r: r[0])
        self._tree_regions = regions
        self._tree_rows = tree_rows

        wanted = None
        if select_path is not None:
            wanted = os.path.abspath(select_path)
        elif not reset_selection and self._selected_path:
            wanted = os.path.abspath(self._selected_path)
        idx = None
        if wanted is not None:
            for i, r in enumerate(tree_rows):
                if os.path.abspath(r[4]) == wanted:
                    idx = i
                    break
        if idx is None and tree_rows:
            idx = 0
        self._selected_index = idx
        sel_region = tree_rows[idx] if idx is not None else None
        self._selected_path = sel_region[4] if sel_region is not None else None

        self._apply_split_region()
        self.widget.set_tree_mode(
            True, regions, sel_region,
            keyboard=(self._focus == "tree" and not self.term.alt_active),
        )
        self.widget.on_term_update()

    def _clear_shell_pane(self) -> None:
        if not self._tree_enabled:
            return
        cols = self.term.cols
        rows = self.term.rows
        p = self.term.primary
        for r in range(self._tree_h, rows):
            p.rows[r] = Row(cols)
        p.cy = min(self._tree_h, rows - 1)
        p.cx = 0
        p.wrapnext = False
        p.scroll_top = min(self._tree_h, rows - 1)
        p.scroll_bottom = rows - 1
        self.widget.on_term_update()

    # -------------------------------------------------------- drzewo: nawigacja
    def _set_focus(self, focus: str, sync: bool = True) -> None:
        if focus not in ("tree", "shell"):
            return
        if focus == "tree" and not self._tree_enabled:
            return
        self._focus = focus
        if focus == "tree":
            sel = None
            if self._tree_rows and self._selected_index is not None:
                if 0 <= self._selected_index < len(self._tree_rows):
                    sel = self._tree_rows[self._selected_index]
            self.widget.set_tree_selected(sel)
            self.widget.set_tree_keyboard(True)
            self.widget.grab_focus()
        else:
            if sync and self._tree_enabled and self._tree_sync_pending:
                self._sync_shell_to_tree()
            self.widget.set_tree_keyboard(False)
            self.widget.grab_focus()

    def _sync_shell_to_tree(self) -> None:
        if not self._session_started or self._closed:
            return
        if not self._shell_at_prompt():
            return
        cur = self._shell_cwd()
        target = self._tree_root
        self._tree_sync_pending = False
        if cur is None or os.path.abspath(cur) != os.path.abspath(target):
            self.session.write("cd -- " + self._quote_path(target) + "\r")

    def _tree_navigate(self, path: str, select_path: str | None = None,
                       sync_pending: bool = True) -> None:
        try:
            path = os.path.abspath(path)
        except Exception:
            return
        if not os.path.isdir(path):
            return
        self._tree_root = path
        if sync_pending:
            self._tree_sync_pending = True
        self._focus = "tree"
        self._render_tree_pane(select_path=select_path,
                               reset_selection=(select_path is None))
        self.widget.grab_focus()

    def _select_index(self, idx: int | None) -> None:
        if not self._tree_rows:
            self._selected_index = None
            self._selected_path = None
            self.widget.set_tree_selected(None)
            return
        if idx is None:
            idx = 0
        idx = max(0, min(len(self._tree_rows) - 1, idx))
        self._selected_index = idx
        reg = self._tree_rows[idx]
        self._selected_path = reg[4]
        self.widget.set_tree_selected(reg)

    def _move_selection(self, delta: int) -> None:
        if not self._tree_rows:
            return
        cur = self._selected_index if self._selected_index is not None else 0
        self._select_index(cur + delta)

    def _select_path(self, path: str) -> None:
        try:
            target = os.path.abspath(path)
        except Exception:
            return
        for i, r in enumerate(self._tree_rows):
            if os.path.abspath(r[4]) == target:
                self._select_index(i)
                return

    def _selected_region(self):
        if not self._tree_rows or self._selected_index is None:
            return None
        if 0 <= self._selected_index < len(self._tree_rows):
            return self._tree_rows[self._selected_index]
        return None

    def _activate_selected(self) -> None:
        reg = self._selected_region()
        if reg is None:
            return
        if reg[3] == "cd":
            self._tree_navigate(reg[4])
        elif reg[3] == "open":
            self._open_file(reg[4])

    def _tree_go_up(self) -> None:
        old = self._tree_root
        parent = os.path.dirname(old.rstrip(os.sep)) or os.sep
        if parent == old:
            return
        self._tree_navigate(parent, select_path=old, sync_pending=True)

    def on_tree_click(self, action: str, payload: str) -> None:
        if self._closed:
            return
        if self._overlay is not None:
            self._overlay_click(action, payload)
            return
        if not self._tree_enabled or self.term.alt_active:
            return
        if action == "cd":
            self._tree_navigate(payload)
        elif action == "open":
            self._focus = "tree"
            self._select_path(payload)
            self._set_focus("tree")
            self._open_file(payload)
        elif action == "shell":
            self._set_focus("shell", sync=True)

    def on_shell_click(self) -> None:
        if self._closed or self._overlay is not None:
            return
        if not self._tree_enabled or self.term.alt_active:
            return
        if self._focus != "shell":
            self._set_focus("shell", sync=True)

    def handle_f6_key(self) -> bool:
        if self._overlay is not None:
            return True
        if not self._tree_enabled or self.term.alt_active:
            return False
        if self._focus == "tree":
            self._set_focus("shell", sync=True)
        else:
            self._set_focus("tree")
        return True

    def handle_tree_key(self, widget, controller, keyval, keycode, state) -> bool:
        if self._overlay is not None:
            return self._overlay_key(keyval, state)
        if not self._tree_enabled or self.term.alt_active:
            return False
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        lower = Gdk.keyval_to_lower(keyval)

        if keyval in (Gdk.KEY_F6, Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            self._set_focus("shell", sync=True)
            return True
        if keyval == Gdk.KEY_F11:
            self.toggle_fullscreen()
            return True
        if ctrl and shift:
            if lower == Gdk.KEY_t:
                self.cycle_theme(1)
            elif lower == Gdk.KEY_n:
                self.new_window()
            elif lower in (Gdk.KEY_w, Gdk.KEY_q):
                self.close_window()
            elif lower == Gdk.KEY_f:
                self.toggle_fullscreen()
            elif keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self.widget.zoom_font(1)
            elif keyval in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
                self.widget.zoom_font(-1)
            elif keyval in (Gdk.KEY_0, Gdk.KEY_parenright, Gdk.KEY_KP_0):
                self.widget.zoom_font(0)
            return True
        if ctrl or alt:
            return True

        if keyval == Gdk.KEY_Up:
            self._move_selection(-1)
            return True
        if keyval == Gdk.KEY_Down:
            self._move_selection(1)
            return True
        if keyval == Gdk.KEY_Home:
            self._select_index(0)
            return True
        if keyval == Gdk.KEY_End:
            self._select_index(len(self._tree_rows) - 1)
            return True
        if keyval == Gdk.KEY_Page_Up:
            self._move_selection(-max(1, self._tree_h // 2))
            return True
        if keyval == Gdk.KEY_Page_Down:
            self._move_selection(max(1, self._tree_h // 2))
            return True
        if keyval in (Gdk.KEY_Left, Gdk.KEY_BackSpace):
            self._tree_go_up()
            return True
        if keyval == Gdk.KEY_Right:
            reg = self._selected_region()
            if reg is not None and reg[3] == "cd":
                self._tree_navigate(reg[4])
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_ISO_Enter, Gdk.KEY_KP_Enter):
            if self._selected_region() is not None:
                self._activate_selected()
            else:
                self._set_focus("shell", sync=True)
            return True
        if keyval == Gdk.KEY_Escape:
            self._set_focus("shell", sync=True)
            return True

        unicode = Gdk.keyval_to_unicode(keyval)
        if unicode:
            ch = chr(unicode)
            if ch.isprintable():
                self._set_focus("shell", sync=True)
                if self._closed:
                    return True
                if not self._session_started:
                    self._start_shell(self._tree_root)
                    GLib.timeout_add(200, self._forward_char, ch)
                else:
                    self.session.write(ch)
        return True

    def _forward_char(self, ch: str):
        if not self._closed and self._session_started:
            self.session.write(ch)
        return False

    # --------------------------------------------------------- drzewo: nakładka
    def _on_tree_request(self, payload: str) -> None:
        self._pending_tree_request = True
        GLib.idle_add(self._handle_tree_request, payload)

    def _handle_tree_request(self, payload: str):
        if self._closed:
            self._pending_tree_request = False
            return False
        root = self._tree_root
        all_flag = False
        depth = None
        try:
            pad = "=" * (-len(payload) % 4)
            data = json.loads(base64.urlsafe_b64decode(payload + pad).decode("utf-8"))
            root = data.get("root") or root
            all_flag = bool(data.get("all", False))
            depth = data.get("depth")
        except Exception:
            pass
        self._pending_tree_request = False
        try:
            root = os.path.abspath(root)
        except Exception:
            return False
        if not os.path.isdir(root):
            return False
        self._tree_show_all = all_flag
        self._tree_depth_limit = depth
        if not self._tree_enabled:
            self._enable_tree_overlay(root)
        else:
            self._tree_root = root
            self._tree_sync_pending = False
            self._focus = "tree"
            self._selected_path = None
            self._render_tree_pane(reset_selection=True)
            self.widget.grab_focus()
        return False

    def _enable_tree_overlay(self, root: str) -> None:
        """Włącza panel drzewa nad działającym shellem (np. po `tree` w --no-tree)."""
        self._tree_enabled = True
        self._tree_root = root
        self._tree_sync_pending = False
        self._focus = "tree"
        self._selected_path = None
        self._compute_split()
        # wyczyść cały ekran główny i historię, żeby zrobić miejsce na układ split
        self.term.feed("\x1b[2J\x1b[3J\x1b[H")
        self._render_tree_pane(reset_selection=True)
        self._clear_shell_pane()
        if self._session_started and self._shell_at_prompt():
            self.session.write("\r")
        self.widget.grab_focus()

    # -------------------------------------------------------------- siatka / UX
    def _on_grid_resized(self) -> None:
        if self._closed:
            return
        if self._overlay is not None:
            if not self._relayout_pending:
                self._relayout_pending = True
                GLib.idle_add(self._overlay_relayout_idle)
            return
        if not self._tree_enabled or self._relayout_pending:
            return
        self._relayout_pending = True
        GLib.idle_add(self._relayout_idle)

    def _overlay_relayout_idle(self):
        self._relayout_pending = False
        if not self._closed and self._overlay is not None:
            self._render_overlay()
        return False

    def _relayout_idle(self):
        self._relayout_pending = False
        if self._closed or not self._tree_enabled:
            return False
        self._compute_split()
        # po zmianie rozmiaru Terminal.resetował obszary przewijania — ustawiamy od nowa
        if not self.term.alt_active:
            self.term.feed("\x1b[2J\x1b[3J\x1b[H")
        self._render_tree_pane(select_path=self._selected_path, reset_selection=False)
        self._clear_shell_pane()
        if self._session_started and not self.term.alt_active and self._shell_at_prompt():
            self.session.write("\r")
        self.widget.set_tree_keyboard(
            self._focus == "tree" and not self.term.alt_active)
        return False

    # ---------------------------------------------------------------- działanie
    def apply_theme(self, name: str) -> None:
        self.theme_name = name
        self._apply_term_theme()
        self.widget.set_theme(name)
        if self._overlay is not None or self._restoring_overlay:
            return
        if self._tree_enabled:
            self._render_tree_pane(select_path=self._selected_path,
                                   reset_selection=False)
            self._set_focus(self._focus, sync=False)


    # ---------------------------------------------------- kreator / motywy (overlay)
    def _apply_theme_quiet(self, name: str) -> None:
        self._restoring_overlay = True
        try:
            self.app.set_theme(name)
        finally:
            self._restoring_overlay = False

    def _on_theme_set(self, name: str) -> None:
        GLib.idle_add(self._apply_theme_command, name)

    def _apply_theme_command(self, name: str):
        if self._closed or self._overlay is not None:
            return False
        if name in THEMES:
            self._restoring_overlay = True
            try:
                self.app.apply_theme_and_save(name)
            finally:
                self._restoring_overlay = False
            # odśwież drzewo w nowych kolorach
            if self._tree_enabled and not self.term.alt_active:
                self._render_tree_pane(select_path=self._selected_path,
                                       reset_selection=False)
                self._set_focus(self._focus, sync=False)
        return False

    def _on_theme_picker_request(self) -> None:
        self._pending_overlay_request = True
        GLib.idle_add(self._handle_theme_picker_request)

    def _handle_theme_picker_request(self):
        self._pending_overlay_request = False
        if (self._closed or self._overlay is not None or self.term.alt_active
                or not self._session_started):
            return False
        idx = THEME_ORDER.index(self.theme_name) if self.theme_name in THEME_ORDER else 0
        self._overlay = {"kind": "themes", "index": idx,
                         "original_theme": self.theme_name}
        self._render_overlay()
        return False

    def _on_config_request(self) -> None:
        self._pending_overlay_request = True
        GLib.idle_add(self._handle_config_request)

    def _handle_config_request(self):
        self._pending_overlay_request = False
        if (self._closed or self._overlay is not None or self.term.alt_active
                or not self._session_started):
            return False
        self._open_config_overlay(initial=False)
        return False

    def _open_config_overlay(self, initial: bool = False) -> None:
        if self._overlay is not None:
            return
        values = {
            "theme": self.theme_name,
            "font_size": float(self.widget.font_size),
            "layout": "split" if self._tree_enabled else "plain",
            "shell": self._shell_path,
        }
        first = bool(initial and self.app.first_run)
        self._overlay = {
            "kind": "config",
            "index": 0,
            "values": dict(values),
            "defaults": dict(values),
            "initial": bool(initial),
            "first_run": first,
            "original_theme": self.theme_name,
            "original_font_size": float(self.widget.font_size),
            "shells": available_shells(values["shell"]),
        }
        self._render_overlay()

    def _render_overlay(self) -> None:
        ov = self._overlay
        if ov is None or self._closed:
            return
        cols, rows = self.term.cols, self.term.rows
        if ov["kind"] == "config":
            text, regions = render_config_screen(
                cols, rows, self.theme_name, ov["values"], ov["index"],
                self.theme_name, first_run=ov["first_run"], shells=ov["shells"])
        else:
            text, regions = render_theme_screen(cols, rows, self.theme_name,
                                                ov["index"])
        lines = text.splitlines()[:rows]
        p = self.term.primary
        p.scroll_top = 0
        p.scroll_bottom = rows - 1
        self.term.feed("\x1b[2J\x1b[3J\x1b[H")
        self.term.feed("\r\n".join(lines))
        self.widget.set_tree_mode(True, regions, None, keyboard=True)
        self.widget.on_term_update()
        self.widget.grab_focus()

    def _overlay_zoom(self, delta: int) -> None:
        ov = self._overlay
        if ov is None:
            return
        self.widget.zoom_font(delta)
        if ov["kind"] == "config":
            ov["values"]["font_size"] = float(self.widget.font_size)
        self._render_overlay()

    def _on_font_changed(self, size: float) -> None:
        size = float(size)
        self.opts.font_size = size
        self.app.opts.font_size = size
        if self._overlay is not None or self.app.first_run:
            return
        # zmiana rozmiaru czcionki (Ctrl+Shift+ +/-/0) zapisuje się automatycznie
        self.app.persist_config(font_size=size)

    def _config_change(self, field: str, step: int) -> None:
        ov = self._overlay
        if ov is None or ov["kind"] != "config":
            return
        values = ov["values"]
        old = values.get(field)
        new = cycle_value(field, old, step, ov["shells"])
        values[field] = new
        if field == "theme" and new != self.theme_name:
            self.app.set_theme(new)
        elif field == "font_size":
            try:
                new_size = float(new)
            except (TypeError, ValueError):
                new_size = self.widget.font_size
            if abs(self.widget.font_size - new_size) > 1e-6:
                # zmiana czcionki działa od razu: przelicza siatkę, PTY i ekran kreatora
                self.widget.set_font_size(new_size)
                self._refit_current()
        self._render_overlay()

    def _overlay_key(self, keyval, state) -> bool:
        ov = self._overlay
        if ov is None:
            return True
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        if ctrl and shift:
            if keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self._overlay_zoom(1)
            elif keyval in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
                self._overlay_zoom(-1)
            elif keyval in (Gdk.KEY_0, Gdk.KEY_parenright, Gdk.KEY_KP_0):
                self._overlay_zoom(0)
            return True
        if ctrl or alt:
            return True
        if ov["kind"] == "config":
            idx = ov["index"]
            if keyval == Gdk.KEY_Escape:
                self._overlay_cancel()
                return True
            if keyval in (Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab):
                ov["index"] = (idx - 1) % 6
                self._render_overlay()
                return True
            if keyval in (Gdk.KEY_Down, Gdk.KEY_Tab):
                ov["index"] = (idx + 1) % 6
                self._render_overlay()
                return True
            if keyval in (Gdk.KEY_Left, Gdk.KEY_Right):
                if idx < len(FIELDS):
                    self._config_change(FIELDS[idx], -1 if keyval == Gdk.KEY_Left else 1)
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_ISO_Enter, Gdk.KEY_KP_Enter,
                          Gdk.KEY_space, Gdk.KEY_KP_Space):
                if idx < len(FIELDS):
                    self._config_change(FIELDS[idx], 1)
                elif idx == 4:
                    self._overlay_save_config()
                else:
                    self._overlay_cancel()
                return True
            return True
        # wybór motywu
        idx = ov["index"]
        if keyval == Gdk.KEY_Escape:
            self._overlay_cancel()
            return True
        if keyval in (Gdk.KEY_Up, Gdk.KEY_Left):
            ov["index"] = (idx - 1) % len(THEME_ORDER)
            self._theme_preview()
            return True
        if keyval in (Gdk.KEY_Down, Gdk.KEY_Right, Gdk.KEY_Tab):
            ov["index"] = (idx + 1) % len(THEME_ORDER)
            self._theme_preview()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_ISO_Enter, Gdk.KEY_KP_Enter,
                      Gdk.KEY_space):
            self._overlay_apply_theme()
            return True
        return True

    def _overlay_click(self, action: str, payload: str) -> None:
        ov = self._overlay
        if ov is None:
            return
        if ov["kind"] == "config":
            if action in ("cfg_prev", "cfg_next") and payload in FIELDS:
                ov["index"] = FIELDS.index(payload)
                self._config_change(payload, -1 if action == "cfg_prev" else 1)
            elif action == "cfg_save":
                self._overlay_save_config()
            elif action == "cfg_cancel":
                self._overlay_cancel()
            return
        if action == "theme_select" and payload in THEME_ORDER:
            ov["index"] = THEME_ORDER.index(payload)
            self._theme_preview()
        elif action == "theme_apply":
            self._overlay_apply_theme()
        elif action == "theme_cancel":
            self._overlay_cancel()

    def _theme_preview(self) -> None:
        ov = self._overlay
        if ov is None or ov["kind"] != "themes":
            return
        name = THEME_ORDER[max(0, min(len(THEME_ORDER) - 1, ov["index"]))]
        if name != self.theme_name:
            self.app.set_theme(name)
        self._render_overlay()

    def _resize_session(self) -> None:
        self.session.resize(
            self.term.cols, self.term.rows,
            self.term.cols * self.widget.cell_w,
            self.term.rows * self.widget.cell_h,
        )

    def _refit_current(self) -> None:
        w, h = self.widget.get_width(), self.widget.get_height()
        if w > 1 and h > 1:
            cols = max(2, (w - 2 * self.widget.pad_x) // self.widget.cell_w)
            rows = max(1, (h - 2 * self.widget.pad_y) // self.widget.cell_h)
            self.widget._fit_to(cols, rows)
            self._resize_session()

    def _set_shell(self, shell_path: str) -> None:
        if self._session_started or not shell_path:
            return
        self._shell_path = shell_path
        if self.opts.command:
            argv = list(self.opts.command)
        else:
            argv = [shell_path]
        self._argv = argv
        self._env["SHELL"] = shell_path
        self._env["TERMIIIINAL_SHELL"] = shell_path
        self.session = PtySession(
            argv, cwd=self._start_cwd, env=self._env,
            cols=self.term.cols, rows=self.term.rows,
            on_data=self._on_pty_data, on_exit=self._on_pty_exit,
        )
        self.widget.session = self.session

    def _apply_overlay_values(self, initial: bool, values: dict) -> None:
        new_size = float(values.get("font_size", self.widget.font_size))
        self.widget.set_tree_mode(False)
        self.widget.set_tree_keyboard(False)
        if abs(self.widget.font_size - new_size) > 1e-6:
            self.widget.set_font_size(new_size)
            self._refit_current()
        self._tree_enabled = values.get("layout", "split") == "split"
        if initial:
            shell = values.get("shell")
            if shell and shell != self._shell_path:
                self._set_shell(shell)
            self._tree_root = self._start_cwd
            self._focus = "tree" if self._tree_enabled else "shell"
            self._selected_path = None
            self._start_main_ui()
        else:
            self._restore_running_ui_after_overlay()

    def _overlay_save_config(self) -> None:
        ov = self._overlay
        if ov is None:
            return
        values = dict(ov["values"])
        initial = ov["initial"]
        self._overlay = None
        self._apply_theme_quiet(values["theme"])
        self.app.persist_config(
            theme=values["theme"],
            font_size=float(values["font_size"]),
            layout=values.get("layout", "split"),
            shell=values.get("shell"),
        )
        self.app.apply_config_to_defaults(values)
        if (not initial and values.get("shell")
                and values["shell"] != self._shell_path):
            old = self.session
            old.on_data = None
            old.on_exit = None
            try:
                old.terminate()
            except Exception:
                pass
            self._session_started = False
            self._set_shell(values["shell"])
        self._apply_overlay_values(initial=initial, values=values)

    def _overlay_cancel(self) -> None:
        ov = self._overlay
        if ov is None:
            return
        orig = ov["original_theme"]
        kind = ov["kind"]
        initial = ov["initial"]
        first = ov["first_run"]
        self._overlay = None
        self._apply_theme_quiet(orig)
        orig_font = float(ov.get("original_font_size", self.widget.font_size))
        if kind == "config" and first:
            values = dict(ov.get("defaults") or ov["values"])
            self.app.persist_config(
                theme=values["theme"],
                font_size=float(values["font_size"]),
                layout=values.get("layout", "split"),
                shell=values.get("shell"),
            )
            self.app.apply_config_to_defaults(values)
            self._apply_overlay_values(initial=True, values=values)
            return
        if initial:
            values = {
                "font_size": orig_font,
                "layout": "split" if self._tree_enabled else "plain",
                "theme": orig,
                "shell": self._shell_path,
            }
            self._apply_overlay_values(initial=True, values=values)
            return
        if abs(self.widget.font_size - orig_font) > 1e-6:
            self.widget.set_tree_mode(False)
            self.widget.set_font_size(orig_font)
            self._refit_current()
        self._restore_running_ui_after_overlay()

    def _overlay_apply_theme(self) -> None:
        ov = self._overlay
        if ov is None or ov["kind"] != "themes":
            return
        name = THEME_ORDER[max(0, min(len(THEME_ORDER) - 1, ov["index"]))]
        self._overlay = None
        self._restoring_overlay = True
        try:
            self.app.apply_theme_and_save(name)
        finally:
            self._restoring_overlay = False
        self._restore_running_ui_after_overlay()

    def _restore_running_ui_after_overlay(self) -> None:
        self.widget.set_tree_mode(False)
        self.widget.set_tree_keyboard(False)
        self.term.feed("\x1b[2J\x1b[3J\x1b[H")
        self._compute_split()
        if self._tree_enabled:
            self._apply_split_region()
            self._render_tree_pane(select_path=self._selected_path,
                                   reset_selection=False)
            self._clear_shell_pane()
            self._apply_split_region()
            if not self._session_started:
                self._start_shell(self._tree_root)
                self._start_clean_timer()
            elif self._shell_at_prompt():
                self.session.write("\r")
            self._focus = "tree"
            self._set_focus("tree", sync=False)
        else:
            p = self.term.primary
            p.scroll_top = 0
            p.scroll_bottom = self.term.rows - 1
            p.cy = 0
            p.cx = 0
            p.wrapnext = False
            self.widget.on_term_update()
            if not self._session_started:
                self._start_shell(self._start_cwd)
            elif self._shell_at_prompt():
                self.session.write("\r")
            self._focus = "shell"
            self.widget.set_tree_keyboard(False)
            self.widget.grab_focus()

    def new_window(self) -> None:
        cwd = self._tree_root if self._tree_enabled else self._shell_cwd()
        self.app.open_new_window(cwd=cwd)

    def close_window(self) -> None:
        self.close()

    def cycle_theme(self, step: int = 1) -> None:
        self.app.cycle_theme(step)

    def toggle_fullscreen(self) -> None:
        if self.is_fullscreen():
            self.unfullscreen()
        else:
            self.fullscreen()

    # ------------------------------------------------------------- start / close
    def _on_map(self, widget) -> None:
        GLib.idle_add(self._focus_widget)
        GLib.idle_add(self._first_map_ready)

    def _focus_widget(self):
        if not self._closed:
            self.widget.grab_focus()
        return False

    def _first_map_ready(self):
        if self._closed or self._first_map_done:
            return False
        self._first_map_done = True
        w, h = self.widget.get_width(), self.widget.get_height()
        self.widget._ensure_metrics()
        if w > 1 and h > 1:
            cols = max(2, (w - 2 * self.widget.pad_x) // self.widget.cell_w)
            rows = max(1, (h - 2 * self.widget.pad_y) // self.widget.cell_h)
            self.widget._fit_to(cols, rows)
            self._resize_session()

        if self._show_config_on_start:
            self._show_config_on_start = False
            self._open_config_overlay(initial=True)
            return False
        self._start_main_ui()
        return False

    def _start_main_ui(self) -> None:
        """Start normalnego widoku: drzewo (jeśli włączone) + shell."""
        self._compute_split()
        self.widget.set_tree_mode(False)
        self.widget.set_tree_keyboard(False)
        self.term.feed("\x1b[2J\x1b[3J\x1b[H")
        self._focus = "tree" if self._tree_enabled else "shell"
        if self._tree_enabled:
            self._apply_split_region()
            self._render_tree_pane(reset_selection=True)
        else:
            p = self.term.primary
            p.scroll_top = 0
            p.scroll_bottom = self.term.rows - 1
            p.cy = 0
            p.cx = 0
            p.wrapnext = False
            self.widget.on_term_update()
        cwd = self._tree_root if self._tree_enabled else self._start_cwd
        self._start_shell(cwd)
        if self._tree_enabled:
            self._start_clean_timer()
        self.widget.set_tree_keyboard(self._focus == "tree")
        self.widget.grab_focus()

    def _start_shell(self, cwd: str) -> None:
        if self._closed or self._session_started:
            return
        self.session.cwd = cwd
        if self._tree_enabled:
            self._apply_split_region()
        self._resize_session()
        self._session_started = True
        self._session_start_time = time.monotonic()
        self.session.start()

    def _start_clean_timer(self) -> None:
        self._clean_done = False
        self._saw_pty_output = False
        self._last_pty_time = 0.0
        if self._clean_timer is not None:
            GLib.source_remove(self._clean_timer)
        self._clean_timer = GLib.timeout_add(120, self._maybe_clean_shell_pane)

    def _maybe_clean_shell_pane(self):
        if self._closed or self._clean_done or not self._tree_enabled:
            self._clean_timer = None
            return False
        if self.widget._user_interacted:
            self._clean_done = True
            self._clean_timer = None
            return False
        now = time.monotonic()
        if now - self._session_start_time > 10.0:
            self._clean_done = True
            self._clean_timer = None
            return False
        if (self._saw_pty_output and now - self._last_pty_time >= 0.30
                and self._shell_at_prompt() and not self.term.alt_active):
            self._clear_shell_pane()
            self.session.write("\r")
            self._clean_done = True
            self._clean_timer = None
            return False
        return True

    def _on_close_request(self, *_):
        if self._closed:
            return False
        self._closed = True
        if self._clean_timer is not None:
            GLib.source_remove(self._clean_timer)
            self._clean_timer = None
        try:
            self.session.terminate()
        except Exception:
            pass
        self.app.remove_window(self)
        return False
