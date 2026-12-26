"""Termiiiinal — widżet terminala (GTK4 DrawingArea + Pango/Cairo + wejście)."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

import cairo  # noqa: E402
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from .themes import hex_to_rgb, resolve_theme  # noqa: E402
from .vt import (  # noqa: E402
    BLINK, BOLD, DIM, DOUBLE_UNDERLINE, HIDDEN, INVERSE, ITALIC,
    STRIKE, UNDERLINE,
)

FUNCTION_KEYS = {
    Gdk.KEY_F1: ("P", None), Gdk.KEY_F2: ("Q", None),
    Gdk.KEY_F3: ("R", None), Gdk.KEY_F4: ("S", None),
    Gdk.KEY_F5: (None, 15), Gdk.KEY_F6: (None, 17),
    Gdk.KEY_F7: (None, 18), Gdk.KEY_F8: (None, 19),
    Gdk.KEY_F9: (None, 20), Gdk.KEY_F10: (None, 21),
    Gdk.KEY_F11: (None, 23), Gdk.KEY_F12: (None, 24),
}

KEYPAD_APP = {
    Gdk.KEY_KP_0: "p", Gdk.KEY_KP_1: "q", Gdk.KEY_KP_2: "r",
    Gdk.KEY_KP_3: "s", Gdk.KEY_KP_4: "t", Gdk.KEY_KP_5: "u",
    Gdk.KEY_KP_6: "v", Gdk.KEY_KP_7: "w", Gdk.KEY_KP_8: "x",
    Gdk.KEY_KP_9: "y", Gdk.KEY_KP_Decimal: "n", Gdk.KEY_KP_Separator: "l",
    Gdk.KEY_KP_Add: "k", Gdk.KEY_KP_Subtract: "m",
    Gdk.KEY_KP_Multiply: "j", Gdk.KEY_KP_Divide: "o",
    Gdk.KEY_KP_Enter: "M", Gdk.KEY_KP_Equal: "X",
}


def _blend(a, b, t: float):
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t)


class _RowTile:
    """Bufor jednego wiersza (ARGB32) + migawka treści do wykrywania zmian."""
    __slots__ = ("surface", "cr", "text", "width", "attr", "sc0", "sc1", "serial")

    def __init__(self, width: int, height: int):
        self.surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        self.cr = cairo.Context(self.surface)
        self.text = None
        self.width = None
        self.attr = None
        self.sc0 = None
        self.sc1 = None
        self.serial = 0


class TerminalWidget(Gtk.DrawingArea):
    """Renderuje Terminal i tłumaczy zdarzenia GTK na sekwencje dla PTY."""

    def __init__(self, term, session, theme_name="neon",
                 font_family="MesloLGS Nerd Font Mono", font_size=13.0):
        super().__init__()
        self.term = term
        self.session = session
        self.window_ref = None
        self.on_font_changed = None

        self.theme_name = theme_name
        self.theme = resolve_theme(theme_name)
        self.font_family = font_family
        self.font_size = float(font_size)
        self.base_font_size = float(font_size)
        self.min_font = 7.0
        self.max_font = 32.0

        # geometria
        self.pad_x = 14
        self.pad_y = 10
        self.cell_w = 10
        self.cell_h = 22
        self.ascent = 17.0
        self.descent = 5.0
        self._text_top = 0.0
        self._pango_ctx = None
        self._pango_size = int(round(self.font_size * Pango.SCALE))
        self._metrics_key = None
        self._layout_cache = {}
        self._glyph_cache = {}
        self._glyph_plain = {}
        self._rgb_cache = {}
        self._alloc_w = 0
        self._alloc_h = 0
        self._cache_surface = None
        self._cache_cr = None
        self._cache_pattern = None
        self._cache_dirty = True
        self._cache_size = (0, 0)
        self._sync_pending = False
        # cache wiersza (reużywa wiersze bez zmian) + stan narysowanych wierszy
        self._row_tiles = []
        self._cache_row_serial = []
        self._tile_serial = 0
        self._tile_metrics = None

        # widok
        self.scroll_offset = 0
        self._seen_pushes = 0
        self._seen_trimmed = 0
        self._was_alt = bool(term.alt_active)
        self.selection = None          # ((vindex, col), (vindex, col))
        self._left_down = False
        self._drag_started = False
        self._press_cell = None
        self._mouse_button = 0
        self._focused = False
        self._blink_on = True
        self._user_interacted = False
        self.tree_mode = False
        self.tree_regions = []
        self.tree_hover = None
        self.tree_selected = None
        self.tree_keyboard = False
        self._hover_region = None
        self.on_grid_resized = None

        # kolory
        self._palette = []
        self._apply_palette()

        # GTK
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_focusable(True)
        self.set_can_focus(True)
        self.set_draw_func(self._draw)
        self._install_controllers()
        self._install_im()
        self._sync_history(force=True)
        GLib.timeout_add(530, self._blink_tick)

    def invalidate(self) -> None:
        """Oznacza warstwę statyczną (tło + komórki) do ponownego narysowania."""
        self._cache_dirty = True

    # --------------------------------------------------------------- kolory
    def _apply_palette(self):
        t = self.theme
        self.bg_rgb = hex_to_rgb(t["bg"])
        self.fg_rgb = hex_to_rgb(t["fg"])
        self.cursor_rgb = hex_to_rgb(t["cursor"])
        self.cursor_text_rgb = hex_to_rgb(t["cursor_text"])
        self.sel_bg_rgb = hex_to_rgb(t["selection_bg"])
        self.sel_fg_rgb = hex_to_rgb(t["selection_fg"])
        pal = [hex_to_rgb(c) for c in t["palette"]]
        if len(pal) < 16:
            pal += [self.fg_rgb] * (16 - len(pal))
        pal = pal[:16]
        levels = (0, 95, 135, 175, 215, 255)
        for r in range(6):
            for g in range(6):
                for b in range(6):
                    pal.append((levels[r] / 255.0, levels[g] / 255.0, levels[b] / 255.0))
        for i in range(24):
            v = (8 + 10 * i) / 255.0
            pal.append((v, v, v))
        self._palette = pal

    def set_theme(self, name: str) -> None:
        self.theme_name = name
        self.theme = resolve_theme(name)
        self._apply_palette()
        self.invalidate()
        self.queue_draw()

    # --------------------------------------------------------- metryki czcionki
    def _ensure_metrics(self, force: bool = False) -> None:
        key = (self.font_family, self.font_size)
        if not force and self._metrics_key == key and self._pango_ctx is not None:
            return
        if self._pango_ctx is None:
            self._pango_ctx = self.create_pango_context()
        self._layout_cache.clear()
        self._glyph_cache.clear()
        self._glyph_plain.clear()
        self._pango_size = max(1, int(round(self.font_size * Pango.SCALE)))
        fd = Pango.FontDescription()
        fd.set_family(self.font_family)
        fd.set_size(self._pango_size)
        layout = Pango.Layout.new(self._pango_ctx)
        layout.set_font_description(fd)
        layout.set_text("M", -1)
        _, logical = layout.get_pixel_extents()
        metrics = self._pango_ctx.get_metrics(fd, None)
        self.ascent = metrics.get_ascent() / Pango.SCALE
        self.descent = metrics.get_descent() / Pango.SCALE
        line_h = self.ascent + self.descent
        self.cell_w = max(1, int(logical.width))
        self.cell_h = max(1, int(round(line_h)))
        self._text_top = (self.cell_h - line_h) / 2.0
        self._metrics_key = key
        self._sync_pixel_metrics()
        self.invalidate()

    def _sync_pixel_metrics(self) -> None:
        """Udostępnia silnikowi VT rozmiary w pikselach (CSI 14/16 t)."""
        term = self.term
        term.cell_pixel_width = int(self.cell_w)
        term.cell_pixel_height = int(self.cell_h)
        term.pixel_width = int(term.cols * self.cell_w)
        term.pixel_height = int(term.rows * self.cell_h)

    def _get_layout(self, text, bold: bool, italic: bool):
        key = (text, bold, italic)
        entry = self._layout_cache.get(key)
        if entry is None:
            fd = Pango.FontDescription()
            fd.set_family(self.font_family)
            fd.set_size(self._pango_size)
            if bold:
                fd.set_weight(Pango.Weight.BOLD)
            if italic:
                fd.set_style(Pango.Style.ITALIC)
            layout = Pango.Layout.new(self._pango_ctx)
            layout.set_font_description(fd)
            layout.set_text(text, -1)
            _, logical = layout.get_pixel_extents()
            entry = (layout, logical.width, logical.height,
                     layout.get_baseline() / Pango.SCALE)
            if len(self._layout_cache) < 6000:
                self._layout_cache[key] = entry
        return entry

    def _get_glyph_mask(self, text: str, bold: bool, italic: bool):
        """Maska A8 pojedynczego klastra (cache) — rysowanie przez mask_surface.

        Zwraca (surface, dx, dy): surface należy nałożyć w (x + dx, y + dy).
        Dzięki temu kolor zmienia się bez ponownego shaping'u Pango, a każdy
        glif to jedno szybkie mask_surface zamiast show_layout.
        """
        key = (text, bold, italic)
        entry = self._glyph_cache.get(key)
        if entry is not None:
            return entry
        layout, lw, lh, baseline = self._get_layout(text, bold, italic)
        pad = 4
        sw = max(self.cell_w, int(lw) + 1) + 2 * pad
        sh = max(self.cell_h, int(lh) + 1) + 2 * pad
        surf = cairo.ImageSurface(cairo.FORMAT_A8, sw, sh)
        mcr = cairo.Context(surf)
        mcr.set_source_rgba(1, 1, 1, 1)
        mcr.move_to(pad, pad)
        PangoCairo.show_layout(mcr, layout)
        surf.flush()
        dx = -pad
        # całkowite offsety trafiają w szybką ścieżkę cairo mask_surface
        # (ułamkowe y włącza wolne próbkowanie bilinearne)
        dy = int(round(self._text_top + self.ascent - baseline)) - pad
        entry = (surf, dx, dy)
        if len(self._glyph_cache) < 12000:
            self._glyph_cache[key] = entry
        return entry

    # ----------------------------------------------------------- rozmiar siatki
    def _fit_to(self, cols: int, rows: int) -> None:
        cols = max(2, int(cols))
        rows = max(1, int(rows))
        self._sync_pixel_metrics()
        if cols == self.term.cols and rows == self.term.rows:
            return
        self.term.resize(cols, rows)
        self._sync_pixel_metrics()
        if self.session is not None:
            self.session.resize(cols, rows, cols * self.cell_w, rows * self.cell_h)
        self.scroll_offset = 0
        self.selection = None
        self._left_down = False
        self._drag_started = False
        self._was_alt = self.term.alt_active
        self._sync_history(force=True)
        self.invalidate()
        if self.on_grid_resized is not None and self.tree_mode:
            self.on_grid_resized()

    def set_tree_mode(self, enabled: bool, regions=None, selected=None,
                      keyboard: bool | None = None) -> None:
        self.tree_mode = bool(enabled)
        self.tree_regions = list(regions or [])
        self.tree_selected = selected
        self.tree_hover = None
        self._hover_region = None
        self._left_down = False
        self._drag_started = False
        self._press_cell = None
        if keyboard is not None:
            self.tree_keyboard = bool(keyboard)
        if not enabled:
            self.tree_keyboard = False
        try:
            self.set_cursor(None)
        except Exception:
            pass
        self.invalidate()
        self.queue_draw()

    def set_tree_keyboard(self, enabled: bool) -> None:
        self.tree_keyboard = bool(enabled)
        self.queue_draw()

    def set_tree_selected(self, region) -> None:
        if region != self.tree_selected:
            self.tree_selected = region
            self.queue_draw()

    def _tree_region_at(self, x: float, y: float):
        col = int((x - self.pad_x) // self.cell_w)
        row = int((y - self.pad_y) // self.cell_h)
        if col < 0 or row < 0 or row >= self.term.rows or col >= self.term.cols:
            return None
        for reg in self.tree_regions:
            if reg[0] == row and reg[1] <= col < reg[2]:
                return reg
        return None

    def set_font_size(self, size: float) -> None:
        size = max(self.min_font, min(self.max_font, float(size)))
        if abs(size - self.font_size) < 1e-6:
            return
        self.font_size = size
        self._ensure_metrics(force=True)
        w, h = self.get_width(), self.get_height()
        if w > 1 and h > 1:
            cols = max(2, (w - 2 * self.pad_x) // self.cell_w)
            rows = max(1, (h - 2 * self.pad_y) // self.cell_h)
            self._fit_to(cols, rows)
        self.queue_draw()
        if self.on_font_changed:
            self.on_font_changed(self.font_size)

    def zoom_font(self, delta: int) -> None:
        if delta == 0:
            self.set_font_size(self.base_font_size)
        else:
            self.set_font_size(self.font_size + delta)

    # -------------------------------------------------------------- historia
    def _sync_history(self, force: bool = False) -> None:
        term = self.term
        s = len(term.scrollback)
        if force:
            self._seen_pushes = term.history_pushes
            self._seen_trimmed = term.history_trimmed
            self.scroll_offset = 0
            return
        dp = term.history_pushes - self._seen_pushes
        dt = term.history_trimmed - self._seen_trimmed
        self._seen_pushes = term.history_pushes
        self._seen_trimmed = term.history_trimmed
        if dt and self.selection:
            self.selection = self._shift_selection(self.selection, -dt)
        if self.scroll_offset > 0:
            self.scroll_offset = max(0, min(s, self.scroll_offset + dp - dt))
        if term.alt_active:
            self.scroll_offset = 0

    @staticmethod
    def _shift_selection(sel, dt: int):
        (a, ac), (b, bc) = sel
        na, nb = a + dt, b + dt
        if nb < 0:
            return None
        if na < 0:
            na, ac = 0, 0
        return ((na, ac), (nb, bc))

    def on_term_update(self) -> None:
        if self.term.sync_output:
            # DEC 2026: aplikacja (np. opencode) składa klatkę z wielu fragmentów;
            # czekamy z przerysowaniem do wyłączenia trybu zsynchronizowanego.
            self._sync_pending = True
            return
        self._sync_pending = False
        self.invalidate()
        self._sync_history()
        if self.term.alt_active != self._was_alt:
            self._was_alt = self.term.alt_active
            self.scroll_offset = 0
            self.selection = None
            self._left_down = False
            self._drag_started = False
        self.queue_draw()

    def _top_vindex(self) -> int:
        s = len(self.term.scrollback)
        if self.term.alt_active:
            return s
        off = max(0, min(self.scroll_offset, s))
        return s - off

    def _scroll_lines(self, delta: int) -> None:
        if self.term.alt_active:
            return
        s = len(self.term.scrollback)
        new = max(0, min(s, self.scroll_offset + delta))
        if new != self.scroll_offset:
            self.scroll_offset = new
            self.invalidate()
            self.queue_draw()

    def _scroll_page(self, direction: int) -> None:
        self._scroll_lines(direction * max(1, self.term.rows - 1))

    def _scroll_to_top(self) -> None:
        if self.term.alt_active:
            return
        self._scroll_lines(len(self.term.scrollback))

    def _scroll_to_bottom(self) -> None:
        self._scroll_lines(-len(self.term.scrollback) - 1)

    def clear_scrollback(self) -> None:
        self.term.clear_scrollback()
        self._sync_history()
        self.scroll_offset = 0
        self.invalidate()
        self.queue_draw()

    # ------------------------------------------------------------- zaznaczanie
    def _selection_norm(self):
        if not self.selection:
            return None
        a, b = self.selection
        return (a, b) if a <= b else (b, a)

    def _cell_at(self, x: float, y: float):
        col = int((x - self.pad_x) // self.cell_w)
        row_i = int((y - self.pad_y) // self.cell_h)
        col = max(0, min(self.term.cols - 1, col))
        row_i = max(0, min(self.term.rows - 1, row_i))
        return (self._top_vindex() + row_i, col)

    def _screen_cell(self, x: float, y: float):
        col = max(0, min(self.term.cols - 1, int((x - self.pad_x) // self.cell_w)))
        row_i = max(0, min(self.term.rows - 1, int((y - self.pad_y) // self.cell_h)))
        return col, row_i

    @staticmethod
    def _cell_is_word(row, col: int) -> bool:
        if col < 0 or col >= len(row.width):
            return False
        if row.width[col] == 0:
            return True
        ch = row.text[col]
        return bool(ch) and not ch.isspace()

    def _word_at(self, vindex: int, col: int):
        row = self.term.row_at(vindex)
        if row is None:
            return (vindex, col), (vindex, col)
        while col > 0 and row.width[col] == 0:
            col -= 1
        if not self._cell_is_word(row, col):
            return (vindex, col), (vindex, col)
        left = col
        while left > 0 and self._cell_is_word(row, left - 1):
            left -= 1
        right = col
        while right + 1 < self.term.cols and self._cell_is_word(row, right + 1):
            right += 1
        return (vindex, left), (vindex, right)

    def selected_text(self) -> str:
        sel = self._selection_norm()
        if not sel:
            return ""
        (sv, sc), (ev, ec) = sel
        out = []
        for v in range(sv, ev + 1):
            row = self.term.row_at(v)
            if row is None:
                out.append("")
                continue
            c0 = sc if v == sv else 0
            c1 = ec if v == ev else self.term.cols - 1
            c0 = max(0, c0)
            c1 = min(self.term.cols - 1, c1)
            parts = []
            for c in range(c0, c1 + 1):
                if row.width[c] == 0:
                    continue
                parts.append(row.text[c])
            out.append("".join(parts).rstrip())
        return "\n".join(out).rstrip("\n")

    def copy_selection(self) -> bool:
        text = self.selected_text()
        if text:
            self.get_clipboard().set(text)
            return True
        return False

    def set_clipboard_text(self, text: str) -> None:
        self.get_clipboard().set(text)

    def select_all(self) -> None:
        s = len(self.term.scrollback)
        self.scroll_offset = 0
        self.selection = ((0, 0), (s + self.term.rows - 1, self.term.cols - 1))
        self.invalidate()
        self.queue_draw()

    def _apply_selection(self, anchor, active) -> None:
        self.selection = (anchor, active)
        self.invalidate()
        self.queue_draw()

    # --------------------------------------------------------------- schowek
    def paste_clipboard(self) -> None:
        clip = self.get_clipboard()
        clip.read_text_async(None, self._on_paste_clipboard)

    def paste_primary(self) -> None:
        clip = self.get_primary_clipboard()
        clip.read_text_async(None, self._on_paste_primary)

    def _on_paste_clipboard(self, clipboard, result):
        try:
            text = clipboard.read_text_finish(result)
        except GLib.Error:
            return
        if text:
            self.paste_text(text)

    def _on_paste_primary(self, clipboard, result):
        try:
            text = clipboard.read_text_finish(result)
        except GLib.Error:
            text = None
        if text:
            self.paste_text(text)
        else:
            self.paste_clipboard()

    def paste_text(self, text: str) -> None:
        if not text:
            return
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if self.term.bracketed_paste:
            data = "\x1b[200~" + text + "\x1b[201~"
        else:
            data = text.replace("\n", "\r")
        self._send_user(data)

    # --------------------------------------------------------------- wysyłanie
    def _send_user(self, data: str) -> None:
        if not data or self.session is None:
            return
        self._user_interacted = True
        self.scroll_offset = 0
        self.selection = None
        self._blink_on = True
        self.invalidate()
        self.session.write(data)
        self.queue_draw()

    def _send_raw(self, data: str) -> None:
        if data and self.session is not None:
            self.session.write(data)

    # ------------------------------------------------------------- kursory itp.
    def _on_im_commit(self, im, text):
        if text:
            self._send_user(text)

    def _install_im(self) -> None:
        self._im = Gtk.IMContextSimple()
        try:
            self._im.set_client_widget(self)
        except Exception:
            pass
        self._im.connect("commit", self._on_im_commit)

    def _reset_blink(self) -> None:
        self._blink_on = True

    def _blink_tick(self):
        if self._focused and not self.tree_keyboard:
            self._blink_on = not self._blink_on
            if self.term.cursor_visible and self.scroll_offset == 0:
                self.queue_draw()
        return True

    # ------------------------------------------------------------- kontrolery
    def _install_controllers(self) -> None:
        key = Gtk.EventControllerKey()
        key.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key)
        self._key_controller = key

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        self.add_controller(motion)

        focus = Gtk.EventControllerFocus()
        focus.connect("enter", self._on_focus_enter)
        focus.connect("leave", self._on_focus_leave)
        self.add_controller(focus)

        left = Gtk.GestureClick()
        left.set_button(Gdk.BUTTON_PRIMARY)
        left.connect("pressed", self._on_left_pressed)
        left.connect("released", self._on_left_released)
        self.add_controller(left)
        self._left_gesture = left

        right = Gtk.GestureClick()
        right.set_button(Gdk.BUTTON_SECONDARY)
        right.connect("pressed", self._on_right_pressed)
        right.connect("released", self._on_right_released)
        self.add_controller(right)
        self._right_gesture = right

        middle = Gtk.GestureClick()
        middle.set_button(Gdk.BUTTON_MIDDLE)
        middle.connect("pressed", self._on_middle_pressed)
        middle.connect("released", self._on_middle_released)
        self.add_controller(middle)
        self._middle_gesture = middle

        scroll = Gtk.EventControllerScroll()
        scroll.set_flags(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._on_scroll)
        self.add_controller(scroll)

    def _on_focus_enter(self, controller):
        self._focused = True
        self._blink_on = True
        try:
            self._im.focus_in()
        except Exception:
            pass
        if self.term.focus_events and not self.tree_keyboard:
            self._send_raw("\x1b[I")
        self.queue_draw()

    def _on_focus_leave(self, controller):
        self._focused = False
        try:
            self._im.focus_out()
        except Exception:
            pass
        if self.term.focus_events and not self.tree_keyboard:
            self._send_raw("\x1b[O")
        self.queue_draw()

    # --------------------------------------------------------------- klawiatura
    def _mod_param(self, shift, alt, ctrl) -> int:
        return 1 + (1 if shift else 0) + (2 if alt else 0) + (4 if ctrl else 0)

    def _arrow(self, final, shift, alt, ctrl) -> str:
        m = self._mod_param(shift, alt, ctrl)
        if m == 1:
            return ("\x1bO" if self.term.app_cursor else "\x1b[") + final
        return f"\x1b[1;{m}{final}"

    def _home_end(self, final, shift, alt, ctrl) -> str:
        m = self._mod_param(shift, alt, ctrl)
        if m == 1:
            return ("\x1bO" if self.term.app_cursor else "\x1b[") + final
        return f"\x1b[1;{m}{final}"

    @staticmethod
    def _ctrl_code(ch: str):
        if ch in ("@", " "):
            return "\x00"
        if ch == "[":
            return "\x1b"
        if ch == "\\":
            return "\x1c"
        if ch == "]":
            return "\x1d"
        if ch == "^":
            return "\x1e"
        if ch in ("_", "/"):
            return "\x1f"
        if ch == "?":
            return "\x7f"
        lo = ch.lower()
        if "a" <= lo <= "z":
            return chr(ord(lo) - 96)
        if "A" <= ch <= "Z":
            return chr(ord(ch) - 64)
        return None

    def _window_action(self, name: str, *args) -> None:
        if self.window_ref is not None and hasattr(self.window_ref, name):
            getattr(self.window_ref, name)(*args)

    def _on_key_pressed(self, controller, keyval, keycode, state):
        self._user_interacted = True
        return self._handle_key(controller, keyval, keycode, state)

    def _handle_key(self, controller, keyval, keycode, state) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        if state & Gdk.ModifierType.SUPER_MASK:
            return False
        kv = keyval
        lower = Gdk.keyval_to_lower(kv)

        if self.tree_keyboard:
            handler = getattr(self.window_ref, "handle_tree_key", None)
            if handler is not None:
                return handler(self, controller, keyval, keycode, state)
            return True

        if kv == Gdk.KEY_F6 and self.tree_mode:
            handler = getattr(self.window_ref, "handle_f6_key", None)
            if handler is not None and handler():
                return True

        # --- skróty Ctrl+Shift ---
        if ctrl and shift:
            if lower == Gdk.KEY_c:
                self.copy_selection()
                return True
            if lower == Gdk.KEY_v:
                self.paste_clipboard()
                return True
            if lower == Gdk.KEY_a:
                self.select_all()
                return True
            if lower == Gdk.KEY_k:
                self.clear_scrollback()
                return True
            if lower == Gdk.KEY_n:
                self._window_action("new_window")
                return True
            if lower in (Gdk.KEY_w, Gdk.KEY_q):
                self._window_action("close_window")
                return True
            if lower == Gdk.KEY_t:
                self._window_action("cycle_theme", 1)
                return True
            if lower == Gdk.KEY_f:
                self._window_action("toggle_fullscreen")
                return True
            if kv in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self.zoom_font(1)
                return True
            if kv in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
                self.zoom_font(-1)
                return True
            if kv in (Gdk.KEY_0, Gdk.KEY_parenright, Gdk.KEY_KP_0):
                self.zoom_font(0)
                return True
            if kv == Gdk.KEY_Page_Up:
                self._scroll_page(1)
                return True
            if kv == Gdk.KEY_Page_Down:
                self._scroll_page(-1)
                return True
            if kv == Gdk.KEY_Home:
                self._scroll_to_top()
                return True
            if kv == Gdk.KEY_End:
                self._scroll_to_bottom()
                return True

        if kv == Gdk.KEY_F11:
            self._window_action("toggle_fullscreen")
            return True

        if shift and not ctrl and not alt and kv in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down):
            if not self.term.alt_active:
                self._scroll_page(1 if kv == Gdk.KEY_Page_Up else -1)
                return True

        if shift and not ctrl and not alt and kv == Gdk.KEY_Insert:
            self.paste_clipboard()
            return True
        if ctrl and not shift and not alt and kv == Gdk.KEY_Insert:
            if self.copy_selection():
                return True
            return True
        if shift and not ctrl and kv == Gdk.KEY_Delete:
            pass

        # --- zwykłe klawisze terminala ---
        data = None
        if (kv in (Gdk.KEY_Return, Gdk.KEY_ISO_Enter)
                or (kv == Gdk.KEY_KP_Enter and not self.term.app_keypad)):
            # xterm modifyOtherKeys (CSI > 4 ; 1 m): aplikacje typu opencode
            # rozpoznają dzięki temu Shift+Enter (nowa linia) i Ctrl+Enter.
            if self.term.modify_other_keys >= 1 and (shift or alt or ctrl):
                m = self._mod_param(shift, alt, ctrl)
                data = f"\x1b[27;{m};13~"
            else:
                data = "\r"
        elif kv == Gdk.KEY_BackSpace:
            data = ("\x1b" if alt else "") + "\x7f"
        elif kv == Gdk.KEY_Tab and not shift:
            data = "\t"
        elif kv in (Gdk.KEY_ISO_Left_Tab, Gdk.KEY_Tab) and shift:
            data = "\x1b[Z"
        elif kv == Gdk.KEY_Escape:
            data = "\x1b"
        elif kv == Gdk.KEY_Up:
            data = self._arrow("A", shift, alt, ctrl)
        elif kv == Gdk.KEY_Down:
            data = self._arrow("B", shift, alt, ctrl)
        elif kv == Gdk.KEY_Right:
            data = self._arrow("C", shift, alt, ctrl)
        elif kv == Gdk.KEY_Left:
            data = self._arrow("D", shift, alt, ctrl)
        elif kv == Gdk.KEY_Home:
            data = self._home_end("H", shift, alt, ctrl)
        elif kv == Gdk.KEY_End:
            data = self._home_end("F", shift, alt, ctrl)
        elif kv in (Gdk.KEY_Insert, Gdk.KEY_Delete, Gdk.KEY_Page_Up, Gdk.KEY_Page_Down):
            code = {Gdk.KEY_Insert: 2, Gdk.KEY_Delete: 3,
                    Gdk.KEY_Page_Up: 5, Gdk.KEY_Page_Down: 6}[kv]
            m = self._mod_param(shift, alt, ctrl)
            data = f"\x1b[{code}~" if m == 1 else f"\x1b[{code};{m}~"
        elif kv in FUNCTION_KEYS:
            letter, code = FUNCTION_KEYS[kv]
            m = self._mod_param(shift, alt, ctrl)
            if letter is not None:
                data = f"\x1bO{letter}" if m == 1 else f"\x1b[1;{m}{letter}"
            else:
                data = f"\x1b[{code}~" if m == 1 else f"\x1b[{code};{m}~"
        elif self.term.app_keypad and kv in KEYPAD_APP:
            data = "\x1bO" + KEYPAD_APP[kv]
        elif self.term.app_keypad and kv == Gdk.KEY_KP_Enter:
            data = "\x1bOM"
        else:
            unicode = Gdk.keyval_to_unicode(kv)
            if unicode == 0:
                event = controller.get_current_event()
                if event is not None:
                    try:
                        if self._im.filter_keypress(event):
                            return True
                    except Exception:
                        pass
                return False
            ch = chr(unicode)
            if ctrl and unicode < 128:
                code = self._ctrl_code(ch)
                if code is None:
                    return False
                data = ("\x1b" if alt else "") + code
            elif alt:
                data = "\x1b" + ch
            else:
                event = controller.get_current_event()
                if event is not None:
                    try:
                        if self._im.filter_keypress(event):
                            return True
                    except Exception:
                        pass
                data = ch

        if data is not None:
            self._send_user(data)
            return True
        return False

    # ------------------------------------------------------------------ mysz
    def _mouse_report(self, button: int, col: int, row: int,
                      press: bool = True, motion: bool = False) -> None:
        term = self.term
        if term.mouse_sgr:
            suffix = "M" if press else "m"
            self._send_raw(f"\x1b[<{button};{col + 1};{row + 1}{suffix}")
        else:
            if not press:
                button = 3
            c = min(222, col + 1)
            r = min(222, row + 1)
            self._send_raw("\x1b[M" + chr(min(255, 32 + button + (32 if motion else 0)))
                           + chr(32 + c) + chr(32 + r))

    def _on_scroll(self, controller, dx, dy):
        if dy == 0:
            return False
        direction = -1 if dy > 0 else 1  # dy>0 = w dół → wcześniejsza historia
        term = self.term
        if term.mouse_mode:
            # raport kółka do aplikacji (pozycja z ostatniego ruchu myszy)
            x, y = getattr(self, "_last_pointer", (self.pad_x, self.pad_y))
            col, row = self._screen_cell(x, y)
            btn = 64 if dy < 0 else 65
            self._mouse_report(btn, col, row, press=True)
            return True
        if term.alt_active:
            # alternatywny ekran bez myszy: kółko jako strzałki
            seq = ("\x1bO" if term.app_cursor else "\x1b[") + ("A" if dy < 0 else "B")
            self._send_raw(seq * 3)
            return True
        self.scroll_offset = max(0, min(len(term.scrollback), self.scroll_offset + direction * 3))
        self.queue_draw()
        return True

    def _on_motion(self, controller, x, y):
        self._last_pointer = (x, y)
        if self.tree_mode and not self.term.alt_active:
            reg = self._tree_region_at(x, y)
            if reg != self._hover_region:
                self._hover_region = reg
                self.tree_hover = reg
                try:
                    self.set_cursor(
                        Gdk.Cursor.new_from_name("pointer", None) if reg else None)
                except Exception:
                    pass
                self.queue_draw()
            if reg is not None:
                return
        elif self._hover_region is not None:
            self._hover_region = None
            self.tree_hover = None
            try:
                self.set_cursor(None)
            except Exception:
                pass
            self.queue_draw()
        term = self.term
        if (term.mouse_mode == 1003) or (term.mouse_mode == 1002 and self._left_down):
            col, row = self._screen_cell(x, y)
            if term.mouse_mode == 1003 and not self._left_down:
                btn = 35
            else:
                btn = 32 + self._mouse_button
            self._mouse_report(btn, col, row, press=True, motion=True)
            return
        if self._left_down and not term.mouse_mode and self._mouse_button == 0 and self._press_cell is not None:
            cell = self._cell_at(x, y)
            if cell != self._press_cell:
                self._drag_started = True
            if self.selection is not None:
                anchor, _active = self.selection
                self._apply_selection(anchor, cell)

    def _on_left_pressed(self, gesture, n_press, x, y):
        self.grab_focus()
        if self.tree_mode and not self.term.alt_active:
            reg = self._tree_region_at(x, y)
            if reg is not None:
                self._left_down = False
                self._press_cell = None
                if n_press == 1 and self.window_ref is not None:
                    handler = getattr(self.window_ref, "on_tree_click", None)
                    if handler is not None:
                        handler(reg[3], reg[4])
                return
            if self.window_ref is not None:
                handler = getattr(self.window_ref, "on_shell_click", None)
                if handler is not None:
                    handler()
        self._left_down = True
        self._mouse_button = 0
        self._drag_started = False
        term = self.term
        cell = self._cell_at(x, y)
        self._press_cell = cell
        if term.mouse_mode:
            col, row = self._screen_cell(x, y)
            self._mouse_report(0, col, row, press=True)
            return
        state = gesture.get_current_event_state()
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)

        if shift and self.selection is not None:
            anchor, _active = self.selection
            self._apply_selection(anchor, cell)
            self._drag_started = True
            return

        if n_press == 2:
            a, b = self._word_at(*cell)
            self._apply_selection(a, b)
            self._drag_started = True
            return
        if n_press == 3:
            a = (cell[0], 0)
            b = (cell[0], self.term.cols - 1)
            self._apply_selection(a, b)
            self._drag_started = True
            return

        self.selection = (cell, cell)
        self.invalidate()
        self.queue_draw()

    def _on_left_released(self, gesture, n_press, x, y):
        if not self._left_down:
            self._press_cell = None
            return
        term = self.term
        if term.mouse_mode:
            col, row = self._screen_cell(x, y)
            self._mouse_report(0, col, row, press=False)
        elif self._mouse_button == 0 and not self._drag_started:
            # zwykłe kliknięcie czyści zaznaczenie
            if self.selection is not None:
                self.selection = None
                self.invalidate()
            self.queue_draw()
        self._left_down = False
        self._press_cell = None

    def _on_right_pressed(self, gesture, n_press, x, y):
        self.grab_focus()
        if (self.tree_mode and not self.term.alt_active
                and self._tree_region_at(x, y) is not None):
            return
        if self.term.mouse_mode:
            col, row = self._screen_cell(x, y)
            self._mouse_report(2, col, row, press=True)

    def _on_right_released(self, gesture, n_press, x, y):
        if self.term.mouse_mode:
            col, row = self._screen_cell(x, y)
            self._mouse_report(2, col, row, press=False)

    def _on_middle_pressed(self, gesture, n_press, x, y):
        if (self.tree_mode and not self.term.alt_active
                and self._tree_region_at(x, y) is not None):
            return
        if self.term.mouse_mode:
            col, row = self._screen_cell(x, y)
            self._mouse_report(1, col, row, press=True)
        else:
            self.paste_primary()

    def _on_middle_released(self, gesture, n_press, x, y):
        if self.term.mouse_mode:
            col, row = self._screen_cell(x, y)
            self._mouse_report(1, col, row, press=False)

    # -------------------------------------------------------------- rysowanie
    def _draw(self, area, cr, width, height):
        self._ensure_metrics()
        if width != self._alloc_w or height != self._alloc_h:
            self._alloc_w, self._alloc_h = width, height
        cols = max(2, (width - 2 * self.pad_x) // self.cell_w)
        rows = max(1, (height - 2 * self.pad_y) // self.cell_h)
        self._fit_to(cols, rows)

        if (self._cache_dirty or self._cache_surface is None
                or self._cache_size != (width, height)):
            self._rebuild_cache(width, height)
        # Zawsze malujemy pełny obszar bieżącego clipu GTK ze statycznego cache.
        # Nie wolno pomijać tego przy czystym cache — GTK może wywołać draw przy
        # odsłonięciu okna / zmianie pełnego ekranu / resize i wtedy cały clip
        # musi zostać wypełniony (inaczej zostaje czarne tło poza dynamicznymi
        # prostokątami).
        cr.save()
        cr.set_source(self._cache_pattern)
        cr.paint()
        cr.restore()
        self._draw_dynamic(cr, width, height)
        return False

    # ----------------------------------------------------- cache warstwy statycznej
    def _rebuild_cache(self, width: int, height: int) -> None:
        """Aktualizuje warstwę statyczną — tylko zmienione wiersze są rysowane."""
        width = max(1, int(width))
        height = max(1, int(height))
        term = self.term
        new_surface = (
            self._cache_surface is None or self._cache_size != (width, height)
            or self._cache_surface.get_width() != width
            or self._cache_surface.get_height() != height
        )
        metrics = (width, self.theme_name, self._metrics_key,
                   self.cell_w, self.cell_h)
        full = new_surface or self._tile_metrics != metrics

        if new_surface:
            self._cache_surface = cairo.ImageSurface(
                cairo.FORMAT_ARGB32, width, height)
            self._cache_cr = cairo.Context(self._cache_surface)
            self._cache_pattern = cairo.SurfacePattern(self._cache_surface)
            self._cache_size = (width, height)

        if self._tile_metrics != metrics:
            self._row_tiles = [None] * term.rows
            self._tile_metrics = metrics

        if len(self._row_tiles) != term.rows:
            self._row_tiles = [None] * term.rows
            full = True
        if len(self._cache_row_serial) != term.rows:
            self._cache_row_serial = [None] * term.rows
            full = True

        cache_cr = self._cache_cr
        cache_cr.reset_clip()
        if full:
            cache_cr.save()
            cache_cr.set_operator(cairo.OPERATOR_SOURCE)
            cache_cr.set_source_rgb(*self.bg_rgb)
            cache_cr.paint()
            cache_cr.restore()
            self._cache_row_serial = [None] * term.rows

        s = len(term.scrollback)
        offset = 0 if term.alt_active else max(0, min(self.scroll_offset, s))
        top_v = s - offset
        sel = self._selection_norm()
        rows = term.rows
        pad_y = self.pad_y
        cell_h = self.cell_h

        for i in range(rows):
            v = top_v + i
            row = term.row_at(v)
            y = pad_y + i * cell_h
            if row is None:
                if self._cache_row_serial[i] is not None:
                    self._clear_cache_row(cache_cr, width, y)
                    self._cache_row_serial[i] = None
                continue
            if sel and sel[0][0] <= v <= sel[1][0]:
                sc0 = sel[0][1] if v == sel[0][0] else 0
                sc1 = sel[1][1] if v == sel[1][0] else term.cols - 1
            else:
                sc0 = sc1 = None

            tile = self._row_tiles[i]
            if (tile is None or tile.sc0 != sc0 or tile.sc1 != sc1
                    or tile.surface.get_width() != width
                    or tile.surface.get_height() != cell_h
                    or tile.text != row.text or tile.width != row.width
                    or tile.attr != row.attr):
                tile = self._make_row_tile(tile, row, sc0, sc1, width)
                self._row_tiles[i] = tile
            if not full and self._cache_row_serial[i] == tile.serial:
                continue
            if not full:
                self._clear_cache_row(cache_cr, width, y)
            cache_cr.save()
            cache_cr.rectangle(0, y, width, cell_h)
            cache_cr.clip()
            cache_cr.set_operator(cairo.OPERATOR_OVER)
            cache_cr.set_source_surface(tile.surface, 0, y)
            cache_cr.paint()
            cache_cr.restore()
            self._cache_row_serial[i] = tile.serial

        # pasek przewijania (prawy margines) — czyścimy tylko wąski pasek
        strip_w = 14
        if width > strip_w:
            cache_cr.save()
            cache_cr.set_operator(cairo.OPERATOR_SOURCE)
            cache_cr.set_source_rgb(*self.bg_rgb)
            cache_cr.rectangle(width - strip_w, 0, strip_w, height)
            cache_cr.fill()
            cache_cr.restore()
        if not self.tree_mode:
            self._draw_scrollbar(cache_cr, width, height, s, offset)

        self._cache_surface.flush()
        self._cache_dirty = False

    def _clear_cache_row(self, cache_cr, width: int, y: int) -> None:
        cache_cr.save()
        cache_cr.set_operator(cairo.OPERATOR_SOURCE)
        cache_cr.set_source_rgb(*self.bg_rgb)
        cache_cr.rectangle(0, y, width, self.cell_h)
        cache_cr.fill()
        cache_cr.restore()

    def _make_row_tile(self, old_tile, row, sc0, sc1, width: int):
        cell_h = self.cell_h
        if (old_tile is not None and old_tile.surface.get_width() == width
                and old_tile.surface.get_height() == cell_h):
            tile = old_tile
        else:
            tile = _RowTile(width, cell_h)
        tcr = tile.cr
        tcr.save()
        tcr.set_operator(cairo.OPERATOR_CLEAR)
        tcr.paint()
        tcr.restore()
        tcr.save()
        self._paint_row(tcr, row, sc0, sc1, 0)
        tcr.restore()
        tile.text = row.text.copy()
        tile.width = row.width.copy()
        tile.attr = row.attr.copy()
        tile.sc0 = sc0
        tile.sc1 = sc1
        self._tile_serial += 1
        tile.serial = self._tile_serial
        return tile

    def _paint_row(self, cr, row, sc0, sc1, y: int) -> None:
        """Rysuje jeden wiersz w jednym przebiegu.

        Glify i linie trafiają najpierw na przezroczysty tile, a tła (scalane
        w poziome pasy) są dokładane pod spód operatorem DEST_OVER — dzięki
        temu jeden przebieg wystarcza zamiast osobnych pętli na tło i tekst.
        """
        cols = self.term.cols
        pad_x = self.pad_x
        cell_w = self.cell_w
        cell_h = self.cell_h
        palette = self._palette
        rgb_cache = self._rgb_cache
        inv255 = 1.0 / 255.0
        fg0 = self.fg_rgb
        bg0 = self.bg_rgb
        sel_bg = self.sel_bg_rgb
        sel_fg = self.sel_fg_rgb
        width_list = row.width
        text_list = row.text
        attr_list = row.attr

        y_text = y + self._text_top + self.ascent
        thick = max(1.0, cell_h / 16.0)
        y_ul1 = y + cell_h - thick * 1.8
        y_dul1 = y + cell_h - thick * 3.4
        y_dul2 = y + cell_h - thick * 2.0
        y_strike = y + cell_h * 0.55

        bg_runs = []
        run_bg = None
        run_x = 0
        run_w = 0
        line_rects = []
        cur_fg = None
        x = pad_x
        glyph_cache = self._glyph_cache
        plain_cache = self._glyph_plain
        get_glyph = self._get_glyph_mask
        mask_surface = cr.mask_surface
        set_source_rgb = cr.set_source_rgb
        add_bg_run = bg_runs.append
        # cache rozwiązanych kolorów dla kolejnych komórek o tym samym atrybucie
        cache_valid = False
        last_fg_spec = last_bg_spec = None
        last_fg = last_bg = None
        last_flags = -1

        for col in range(cols):
            w = width_list[col]
            if w == 0:
                continue
            cw = w * cell_w
            x_cur = x
            x += cw
            fg_spec, bg_spec, flags = attr_list[col]
            cluster = text_list[col]
            draw_char = bool(cluster) and cluster != " "

            # szybka ścieżka: domyślne kolory, brak atrybutów, brak zaznaczenia
            if (fg_spec is None and bg_spec is None and flags == 0
                    and sc0 is None and not draw_char):
                if run_bg is not None:
                    add_bg_run((run_x, run_w, run_bg))
                    run_bg = None
                continue

            if (cache_valid and sc0 is None and flags == last_flags
                    and fg_spec is last_fg_spec and bg_spec is last_bg_spec):
                fg = last_fg
                bg = last_bg
            else:
                if fg_spec is None:
                    fg = fg0
                elif type(fg_spec) is int:
                    fg = palette[fg_spec] if 0 <= fg_spec < 256 else fg0
                else:
                    fg = rgb_cache.get(fg_spec)
                    if fg is None:
                        fg = (fg_spec[0] * inv255, fg_spec[1] * inv255, fg_spec[2] * inv255)
                        if len(rgb_cache) < 8192:
                            rgb_cache[fg_spec] = fg
                if bg_spec is None:
                    bg = bg0
                elif type(bg_spec) is int:
                    bg = palette[bg_spec] if 0 <= bg_spec < 256 else bg0
                else:
                    bg = rgb_cache.get(bg_spec)
                    if bg is None:
                        bg = (bg_spec[0] * inv255, bg_spec[1] * inv255, bg_spec[2] * inv255)
                        if len(rgb_cache) < 8192:
                            rgb_cache[bg_spec] = bg
                if flags & INVERSE:
                    fg, bg = bg, fg
                if sc0 is not None:
                    if sc0 <= col <= sc1 or (w == 2 and sc0 <= col + 1 <= sc1):
                        bg = sel_bg
                        if fg_spec is None and not (flags & INVERSE):
                            fg = sel_fg
                if flags & DIM:
                    fg = (fg[0] + (bg[0] - fg[0]) * 0.55,
                          fg[1] + (bg[1] - fg[1]) * 0.55,
                          fg[2] + (bg[2] - fg[2]) * 0.55)
                if sc0 is None:
                    cache_valid = True
                    last_fg_spec = fg_spec
                    last_bg_spec = bg_spec
                    last_fg = fg
                    last_bg = bg
                    last_flags = flags

            if bg != bg0:
                if run_bg == bg:
                    run_w += cw
                else:
                    if run_bg is not None:
                        add_bg_run((run_x, run_w, run_bg))
                    run_bg = bg
                    run_x = x_cur
                    run_w = cw
            elif run_bg is not None:
                add_bg_run((run_x, run_w, run_bg))
                run_bg = None

            if flags & HIDDEN:
                continue
            if draw_char:
                if flags & (BOLD | ITALIC):
                    bold = bool(flags & BOLD)
                    italic = bool(flags & ITALIC)
                    if w == 2:
                        self._draw_wide(cr, cluster, bold, italic,
                                        x_cur, y, cw, fg)
                        cur_fg = None
                    else:
                        key = (cluster, bold, italic)
                        entry = glyph_cache.get(key)
                        if entry is None:
                            entry = get_glyph(cluster, bold, italic)
                        surf, gdx, gdy = entry
                        if fg != cur_fg:
                            set_source_rgb(*fg)
                            cur_fg = fg
                        mask_surface(surf, x_cur + gdx, y + gdy)
                elif w == 2:
                    self._draw_wide(cr, cluster, False, False,
                                    x_cur, y, cw, fg)
                    cur_fg = None
                else:
                    entry = plain_cache.get(cluster)
                    if entry is None:
                        entry = get_glyph(cluster, False, False)
                        if len(plain_cache) < 12000:
                            plain_cache[cluster] = entry
                    surf, gdx, gdy = entry
                    if fg != cur_fg:
                        set_source_rgb(*fg)
                        cur_fg = fg
                    mask_surface(surf, x_cur + gdx, y + gdy)

            if flags & (UNDERLINE | DOUBLE_UNDERLINE | STRIKE):
                if flags & DOUBLE_UNDERLINE:
                    line_rects.append((fg, x_cur + 1, y_dul1, cw - 2, thick))
                    line_rects.append((fg, x_cur + 1, y_dul2, cw - 2, thick))
                elif flags & UNDERLINE:
                    line_rects.append((fg, x_cur, y_ul1, cw, thick))
                if flags & STRIKE:
                    line_rects.append((fg, x_cur, y_strike, cw, thick))

        if run_bg is not None:
            add_bg_run((run_x, run_w, run_bg))

        # tła pod spodem (DEST_OVER = źródło chowane za już narysowanymi glifami)
        if bg_runs:
            cr.save()
            cr.set_operator(cairo.OPERATOR_DEST_OVER)
            for bx, bw, bbg in bg_runs:
                set_source_rgb(*bbg)
                cr.rectangle(bx, y, bw, cell_h)
                cr.fill()
            cr.restore()
        for lfg, lx, ly, lw_, lh_ in line_rects:
            set_source_rgb(*lfg)
            cr.rectangle(lx, ly, lw_, lh_)
            cr.fill()

    def _draw_dynamic(self, cr, width: int, height: int) -> None:
        """Rysuje tylko rzeczy zmienne: kursor, hover i zaznaczenie drzewa."""
        term = self.term
        s = len(term.scrollback)
        offset = 0 if term.alt_active else max(0, min(self.scroll_offset, s))
        if (not self.tree_mode and offset == 0 and term.cursor_visible
                and not self.tree_keyboard):
            cursor_blink = term.cursor_blink
            cursor_on = (not cursor_blink) or (not self._focused) or self._blink_on
            active = term.active
            if cursor_on and 0 <= active.cy < term.rows:
                row = term.row_at(s + active.cy)
                if row is not None and 0 <= active.cx < term.cols:
                    self._draw_cursor(cr, row, active.cx, active.cy, term)
        if self.tree_mode:
            if self.tree_keyboard and self.tree_selected is not None:
                self._draw_region(cr, self.tree_selected, strong=True)
            if self.tree_hover is not None:
                self._draw_region(cr, self.tree_hover, strong=False)

    def _draw_cursor(self, cr, row, col: int, row_i: int, term) -> None:
        w = row.width[col]
        if w == 0:
            w = 1
        x = self.pad_x + col * self.cell_w
        y = self.pad_y + row_i * self.cell_h
        cw = w * self.cell_w
        block = term.cursor_shape == 0
        if block:
            if not self._focused:
                cr.set_source_rgb(*self.cursor_rgb)
                cr.set_line_width(max(1.0, self.cell_w / 10.0))
                cr.rectangle(x + 0.5, y + 0.5, cw - 1, self.cell_h - 1)
                cr.stroke()
                return
            cr.set_source_rgb(*self.cursor_rgb)
            cr.rectangle(x, y, cw, self.cell_h)
            cr.fill()
            flags = row.attr[col][2]
            cluster = row.text[col]
            if not (flags & HIDDEN) and cluster and cluster != " ":
                bold = bool(flags & BOLD)
                italic = bool(flags & ITALIC)
                if w == 2:
                    self._draw_wide(cr, cluster, bold, italic, x, y, cw,
                                    self.cursor_text_rgb)
                else:
                    self._draw_narrow(cr, cluster, bold, italic, x, y,
                                      self.cursor_text_rgb)
            if not (flags & HIDDEN) and flags & (UNDERLINE | DOUBLE_UNDERLINE | STRIKE):
                cr.set_source_rgb(*self.cursor_text_rgb)
                thick = max(1.0, self.cell_h / 16.0)
                if flags & (UNDERLINE | DOUBLE_UNDERLINE):
                    if flags & DOUBLE_UNDERLINE:
                        cr.rectangle(x + 1, y + self.cell_h - thick * 3.4, cw - 2, thick)
                        cr.fill()
                    cr.rectangle(x + 1, y + self.cell_h - thick * 2.0, cw - 2, thick)
                    cr.fill()
                if flags & STRIKE:
                    cr.rectangle(x, y + self.cell_h * 0.55, cw, thick)
                    cr.fill()
        else:
            cr.set_source_rgb(*self.cursor_rgb)
            thick = max(2.0, self.cell_w * 0.2)
            if term.cursor_shape == 1:
                cr.rectangle(x, y + self.cell_h - thick, cw, thick)
            else:
                cr.rectangle(x, y, thick, self.cell_h)
            cr.fill()

    def _draw_region(self, cr, reg, strong: bool = False) -> None:
        row, c0, c1 = reg[0], reg[1], reg[2]
        if row < 0 or row >= self.term.rows:
            return
        c0 = max(0, min(self.term.cols, c0))
        c1 = max(0, min(self.term.cols, c1))
        if c1 <= c0:
            return
        x = self.pad_x + c0 * self.cell_w
        y = self.pad_y + row * self.cell_h + 1
        w = (c1 - c0) * self.cell_w
        cr.save()
        self._rounded_rect(cr, x + 1, y, max(0, w - 2), self.cell_h - 2, 5)
        cr.set_source_rgba(*self.cursor_rgb, 0.15 if strong else 0.09)
        cr.fill_preserve()
        cr.set_source_rgba(*self.cursor_rgb, 0.90 if strong else 0.55)
        cr.set_line_width(1.6 if strong else 1.2)
        cr.stroke()
        cr.restore()

    def _draw_narrow(self, cr, cluster, bold, italic, x, y, fg):
        surf, dx, dy = self._get_glyph_mask(cluster, bold, italic)
        cr.set_source_rgb(*fg)
        cr.mask_surface(surf, x + dx, y + dy)

    def _draw_wide(self, cr, cluster, bold, italic, x, y, cw, fg):
        layout, lw, lh, baseline = self._get_layout(cluster, bold, italic)
        if lw <= 0 or lh <= 0:
            return
        scale = min(1.0, cw / lw, self.cell_h / lh)
        dw, dh = lw * scale, lh * scale
        dx = x + (cw - dw) / 2.0
        dy = y + (self.cell_h - dh) / 2.0
        cr.save()
        cr.translate(dx, dy)
        if scale != 1.0:
            cr.scale(scale, scale)
        cr.set_source_rgb(*fg)
        cr.move_to(0, 0)
        PangoCairo.show_layout(cr, layout)
        cr.restore()

    def _draw_scrollbar(self, cr, width, height, s, offset):
        if self.term.alt_active or s <= 0:
            return
        track_x = width - 9
        track_y = self.pad_y
        track_h = max(1, height - 2 * self.pad_y)
        thumb_h = max(22.0, track_h * self.term.rows / (s + self.term.rows))
        ratio = 1.0 - (offset / s if s else 0.0)
        thumb_y = track_y + (track_h - thumb_h) * ratio
        cr.set_source_rgba(*self.fg_rgb, 0.10)
        self._rounded_rect(cr, track_x, track_y, 4, track_h, 2)
        cr.fill()
        cr.set_source_rgba(*self.cursor_rgb, 0.55 if offset == 0 else 0.9)
        self._rounded_rect(cr, track_x, thumb_y, 4, thumb_h, 2)
        cr.fill()

    @staticmethod
    def _rounded_rect(cr, x, y, w, h, r):
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -1.5708, 0)
        cr.arc(x + w - r, y + h - r, r, 0, 1.5708)
        cr.arc(x + r, y + h - r, r, 1.5708, 3.14159)
        cr.arc(x + r, y + r, r, 3.14159, 4.71239)
        cr.close_path()
