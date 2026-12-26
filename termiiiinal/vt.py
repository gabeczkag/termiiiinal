"""Termiiiinal — silnik terminala.

Zawiera kompletny bufor ekranu (primary + alternatywny + scrollback),
parser sekwencji VT100/xterm (CSI, OSC, ESC, SGR 16/256/truecolor)
oraz reflow zawartości przy zmianie rozmiaru okna.

Ten moduł nie zależy od GTK — można go testować bez uruchamiania GUI.
"""
from __future__ import annotations

import base64
import re
import unicodedata

from . import VERSION

# Szybkie skanowanie ciągów drukowalnego ASCII w C (zamiast pętli w Pythonie)
_NON_PRINTABLE_ASCII = re.compile(r"[^\x20-\x7e]")
# Cała sekwencja CSI w jednym dopasowaniu (parametry, pośrednie, finalny znak)
_CSI_FAST = re.compile(r"\x1b\[([0-?]*)([ -/]*)([@-~])")

# ---------------------------------------------------------------------------
# Atrybuty komórki
# ---------------------------------------------------------------------------

DEFAULT_ATTR = (None, None, 0)  # (fg, bg, flags)

BOLD = 1 << 0
DIM = 1 << 1
ITALIC = 1 << 2
UNDERLINE = 1 << 3
BLINK = 1 << 4
INVERSE = 1 << 5
HIDDEN = 1 << 6
STRIKE = 1 << 7
DOUBLE_UNDERLINE = 1 << 8

DEFAULT_TAB = 8
MAX_PARAMS = 64

# Znaki DEC Special Graphics (ESC ( 0) dla zakresu 0x5f..0x7e
DEC_GRAPHICS = {
    "_": " ", "`": "◆", "a": "▒", "b": "␉", "c": "␌", "d": "␍",
    "e": "␊", "f": "°", "g": "±", "h": "␤", "i": "␋", "j": "┘",
    "k": "┐", "l": "┌", "m": "└", "n": "┼", "o": "⎺", "p": "⎻",
    "q": "─", "r": "⎼", "s": "⎽", "t": "├", "u": "┤", "v": "┴",
    "w": "┬", "x": "│", "y": "≤", "z": "≥", "{": "π", "|": "≠",
    "}": "£", "~": "·",
}


def _char_width_nonascii(ch: str) -> int:
    o = ord(ch)
    if o < 32 or 0x7F <= o < 0xA0:
        return 0
    cat = unicodedata.category(ch)
    if cat in ("Mn", "Me", "Cf"):
        return 0
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    return 1


_char_width_cache: dict[str, int] = {}


def char_width(ch: str) -> int:
    """Przybliżona szerokość znaku w komórkach (0, 1 lub 2)."""
    if not ch:
        return 0
    o = ord(ch)
    if 0x20 <= o < 0x7F:
        return 1
    w = _char_width_cache.get(ch)
    if w is None:
        w = _char_width_nonascii(ch)
        if len(_char_width_cache) < 8192:
            _char_width_cache[ch] = w
    return w


def is_extend(ch: str) -> bool:
    """Czy znak dołącza do poprzedniego klastra (łączący, VS, ZWJ, modyfikator)."""
    o = ord(ch)
    if 0x20 <= o < 0x7F:
        return False
    if o == 0x200D:  # ZWJ
        return True
    if 0xFE00 <= o <= 0xFE0F or 0xE0100 <= o <= 0xE01EF:
        return True
    if 0x1F3FB <= o <= 0x1F3FF or 0xE0020 <= o <= 0xE007F:
        return True
    if o == 0x20E3:
        return True
    return unicodedata.category(ch) in ("Mn", "Me", "Mc")


def _is_regional(o: int) -> bool:
    return 0x1F1E6 <= o <= 0x1F1FF


def _is_emoji_base(o: int) -> bool:
    """Bazowe znaki, które z selektorem VS16 zmieniają się w emoji o szer. 2."""
    return (
        0x2300 <= o <= 0x27BF
        or 0x2B00 <= o <= 0x2BFF
        or 0x1F000 <= o <= 0x1FAFF
        or o in (0x00A9, 0x00AE, 0x203C, 0x2049, 0x2122, 0x2139,
                 0x3030, 0x303D, 0x3297, 0x3299)
    )


def _is_blank_cell(text: str, width: int, attr: tuple) -> bool:
    return width == 1 and text == " " and attr == DEFAULT_ATTR


# ---------------------------------------------------------------------------
# Wiersz i bufor
# ---------------------------------------------------------------------------

class Row:
    __slots__ = ("text", "width", "attr", "wrapped")

    def __init__(self, cols: int, attr: tuple = DEFAULT_ATTR):
        self.text = [" "] * cols
        self.width = [1] * cols
        self.attr = [attr] * cols
        self.wrapped = False

    def copy(self) -> "Row":
        r = Row.__new__(Row)
        r.text = self.text.copy()
        r.width = self.width.copy()
        r.attr = self.attr.copy()
        r.wrapped = self.wrapped
        return r

    def plain_text(self, trim: bool = True) -> str:
        out = []
        for t, w in zip(self.text, self.width):
            if w == 0:
                continue
            out.append(t)
        s = "".join(out)
        return s.rstrip() if trim else s

    def __repr__(self) -> str:  # pragma: no cover - pomocnicze
        return f"Row({self.plain_text()!r}, wrapped={self.wrapped})"


class Buffer:
    __slots__ = ("rows", "cx", "cy", "wrapnext", "saved",
                 "scroll_top", "scroll_bottom")

    def __init__(self, rows: int, cols: int):
        self.rows = [Row(cols) for _ in range(rows)]
        self.cx = 0
        self.cy = 0
        self.wrapnext = False
        self.saved = None
        self.scroll_top = 0
        self.scroll_bottom = rows - 1


# ---------------------------------------------------------------------------
# Reflow (zmiana szerokości)
# ---------------------------------------------------------------------------

def _reflow_rows(rows, old_cols, new_cols, cursor_row=None, cursor_col=0):
    """Skleja logiczne linie i zawija je ponownie do `new_cols`.

    Zwraca (nowe_wiersze, pozycja_kursora) gdzie pozycja_kursora to
    (indeks_wiersza, kolumna) albo None.
    """
    new_rows = []
    cursor_pos = None
    i = 0
    n = len(rows)
    while i < n:
        logical = []
        cursor_offset = None
        row_in_line = 0
        while True:
            row = rows[i]
            if cursor_row is not None and i == cursor_row:
                cursor_offset = row_in_line * old_cols + cursor_col
            for c in range(len(row.width)):
                w = row.width[c]
                if w == 0:
                    continue
                logical.append((row.text[c], w, row.attr[c]))
            row_in_line += 1
            i += 1
            if not row.wrapped or i >= n:
                break

        # przytnij końcowe domyślne spacje
        while logical and _is_blank_cell(*logical[-1]):
            logical.pop()
        if cursor_offset is not None:
            total = sum(cl[1] for cl in logical)
            while total < cursor_offset:
                logical.append((" ", 1, DEFAULT_ATTR))
                total += 1

        line_start = len(new_rows)
        ct, cw, ca = [], [], []
        col = 0

        def flush(wrapped):
            pad = new_cols - col
            r = Row.__new__(Row)
            r.text = ct + [" "] * pad
            r.width = cw + [1] * pad
            r.attr = ca + [DEFAULT_ATTR] * pad
            r.wrapped = wrapped
            new_rows.append(r)

        for text, w, attr in logical:
            if col + w > new_cols:
                flush(True)
                ct, cw, ca = [], [], []
                col = 0
            ct.append(text)
            ca.append(attr)
            if w == 2:
                cw.append(2)
                ct.append("")
                cw.append(0)
                ca.append(attr)
            else:
                cw.append(1)
            col += w
        flush(False)

        if cursor_offset is not None:
            line_len = len(new_rows) - line_start
            k = min(cursor_offset // new_cols, line_len - 1)
            cursor_pos = (line_start + k, cursor_offset % new_cols)
    return new_rows, cursor_pos


# ---------------------------------------------------------------------------
# Terminal
# ---------------------------------------------------------------------------

class Terminal:
    """Stan terminala + parser strumienia znaków (już zdekodowanego z UTF-8)."""

    def __init__(self, cols: int = 80, rows: int = 24, max_scrollback: int = 5000):
        self.cols = max(2, int(cols))
        self.rows = max(1, int(rows))
        self.max_scrollback = max(0, int(max_scrollback))
        self.primary = Buffer(self.rows, self.cols)
        self.alt = Buffer(self.rows, self.cols)
        self.alt_active = False
        self.scrollback: list[Row] = []
        self.history_pushes = 0
        self.history_trimmed = 0

        self.cur_attr = DEFAULT_ATTR
        self.autowrap = True
        self.origin_mode = False
        self.insert_mode = False
        self.newline_mode = False
        self.cursor_visible = True
        self.cursor_shape = 0       # 0=blok, 1=podkreślenie, 2=kreska
        self.cursor_blink = True
        self.app_cursor = False
        self.app_keypad = False
        self.bracketed_paste = False
        self.focus_events = False
        self.mouse_mode = 0         # 0, 1000, 1002, 1003
        self.mouse_sgr = False
        self.sync_output = False
        self.grapheme_clustering = False
        self.modify_other_keys = 0  # xterm CSI > 4 ; Pv m (0/1/2)

        # rozmiary w pikselach (do odpowiedzi CSI 14 t / 16 t)
        self.pixel_width = 0
        self.pixel_height = 0
        self.cell_pixel_width = 0
        self.cell_pixel_height = 0

        self.charset_g0 = "B"
        self.charset_g1 = "B"
        self.charset_gl = 0
        self.tabs = list(range(DEFAULT_TAB, self.cols, DEFAULT_TAB))

        self.responses = bytearray()
        self.title = ""
        self.cwd = None
        self.on_bell = None
        self.on_title = None
        self.on_osc52 = None
        self.on_tree_request = None
        self.on_theme_set = None
        self.on_theme_picker = None
        self.on_config_request = None
        # kolory motywu (0..255) do odpowiedzi na zapytania OSC 4/10/11/12
        self.default_fg = (216, 243, 255)
        self.default_bg = (7, 11, 20)
        self.default_cursor = (87, 230, 255)
        self.default_palette = []
        self._dcs_buf = ""

        # parser
        self._state = "ground"
        self._csi_params = ""
        self._csi_inter = ""
        self._osc_buf = ""
        self._charset_target = 0

        # śledzenie ostatniego klastra (dla łączących znaków, emoji, REP)
        self._last_row = None
        self._last_col = 0
        self._last_printed = ""

    # ------------------------------------------------------------------ dostęp
    @property
    def active(self) -> Buffer:
        return self.alt if self.alt_active else self.primary

    def take_responses(self) -> bytes:
        out = bytes(self.responses)
        self.responses.clear()
        return out

    def screen_rows(self) -> list:
        return self.active.rows

    def total_rows(self) -> int:
        return len(self.scrollback) + self.rows

    def row_at(self, vindex: int):
        """Wiersz w indeksie łączonym: scrollback + bieżący ekran."""
        s = len(self.scrollback)
        if vindex < 0:
            return None
        if vindex < s:
            return self.scrollback[vindex]
        if vindex < s + self.rows:
            return self.active.rows[vindex - s]
        return None

    # ------------------------------------------------------------- wprowadzanie
    def feed(self, text: str) -> None:
        if not text:
            return
        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            i += 1
            st = self._state
            if st == "ground":
                o = ord(ch)
                if ch == "\x1b":
                    # szybka ścieżka CSI: \x1b[ parametry final — bez pętli stanów
                    m = _CSI_FAST.match(text, i - 1)
                    if m is not None:
                        params, inter, final = m.groups()
                        i = m.end()
                        if final == "m" and not inter and not params[:1] in ("?", ">", "<", "=", "!"):
                            self._sgr(params)
                        elif final in ("H", "f") and not inter and not params[:1] in ("?", ">", "<", "=", "!"):
                            try:
                                if ";" in params:
                                    a, b = params.split(";", 1)
                                    row = int(a) if a else 1
                                    col = int(b.split(";")[0]) if b else 1
                                else:
                                    row = int(params) if params else 1
                                    col = 1
                                self._cursor_to(max(0, row - 1), max(0, col - 1))
                            except ValueError:
                                self._csi_params = params
                                self._csi_inter = inter
                                self._csi_dispatch(final)
                        else:
                            self._csi_params = params
                            self._csi_inter = inter
                            self._csi_dispatch(final)
                    else:
                        self._state = "esc"
                elif o < 0x20 or o == 0x7F:
                    self._control(ch)
                elif 0x80 <= o <= 0x9F:
                    self._c1(ch)
                elif 0x20 <= o < 0x7F:
                    # szybka ścieżka: ciąg drukowalnego ASCII bez ESC/sterujących
                    cs = self.charset_g0 if self.charset_gl == 0 else self.charset_g1
                    lr = self._last_row
                    if (cs == "B" and not self.insert_mode
                            and not (lr is not None
                                     and lr.text[self._last_col].endswith("\u200d"))):
                        m = _NON_PRINTABLE_ASCII.search(text, i)
                        j = m.start() if m is not None else n
                        if j > i:
                            self._put_ascii_run(text[i - 1:j])
                            i = j
                        else:
                            self._put_ascii_run(ch)
                    else:
                        self._put_printable(ch)
                else:
                    self._put_printable(ch)
            elif st == "esc":
                self._esc(ch)
            elif st == "esc_hash":
                if ch == "8":
                    self._decaln()
                self._state = "ground"
            elif st == "consume_one":
                self._state = "ground"
            elif st == "charset":
                if self._charset_target == 0:
                    self.charset_g0 = ch
                elif self._charset_target == 1:
                    self.charset_g1 = ch
                self._state = "ground"
            elif st == "csi":
                o = ord(ch)
                if 0x40 <= o <= 0x7E:
                    self._csi_dispatch(ch)
                    self._state = "ground"
                elif 0x20 <= o <= 0x2F:
                    if len(self._csi_inter) < 8:
                        self._csi_inter += ch
                elif 0x30 <= o <= 0x3F:
                    if len(self._csi_params) < 256:
                        self._csi_params += ch
                elif ch == "\x1b":
                    self._state = "esc"
                elif o < 0x20:
                    self._control(ch)
            elif st == "osc":
                if ch == "\x07":
                    self._dispatch_osc()
                    self._state = "ground"
                elif ch == "\x1b":
                    self._state = "osc_esc"
                elif ord(ch) >= 0x20 or ch == "\t":
                    if len(self._osc_buf) < 65536:
                        self._osc_buf += ch
            elif st == "osc_esc":
                if ch == "\\":
                    self._dispatch_osc()
                    self._state = "ground"
                else:
                    self._osc_buf = ""
                    self._state = "esc"
                    self._esc(ch)
            elif st == "string":
                if ch == "\x07":
                    self._dispatch_dcs(self._dcs_buf)
                    self._dcs_buf = ""
                    self._state = "ground"
                elif ch == "\x1b":
                    self._state = "string_esc"
                elif len(self._dcs_buf) < 8192:
                    self._dcs_buf += ch
            elif st == "string_esc":
                if ch == "\\":
                    self._dispatch_dcs(self._dcs_buf)
                    self._dcs_buf = ""
                    self._state = "ground"
                else:
                    if len(self._dcs_buf) < 8192:
                        self._dcs_buf += "\x1b" + ch
                    self._state = "string"

    def set_theme_colors(self, fg_rgb, bg_rgb, cursor_rgb) -> None:
        """Kolory motywu (0..255) używane w odpowiedziach OSC 10/11/12."""
        self.default_fg = tuple(int(v) for v in fg_rgb)
        self.default_bg = tuple(int(v) for v in bg_rgb)
        self.default_cursor = tuple(int(v) for v in cursor_rgb)

    def set_theme_palette(self, palette) -> None:
        """Paleta 16 kolorów ANSI (0..255) do odpowiedzi na OSC 4."""
        cols = []
        for rgb in palette or []:
            cols.append(tuple(max(0, min(255, int(v))) for v in rgb[:3]))
        self.default_palette = cols

    def palette_rgb(self, index: int):
        """Kolor palety xterm dla indeksu 0..255 (motyw dla 0..15)."""
        index = int(index)
        if 0 <= index < len(self.default_palette):
            return self.default_palette[index]
        base = [
            (0, 0, 0), (205, 0, 0), (0, 205, 0), (205, 205, 0),
            (0, 0, 238), (205, 0, 205), (0, 205, 205), (229, 229, 229),
            (127, 127, 127), (255, 0, 0), (0, 255, 0), (255, 255, 0),
            (92, 92, 255), (255, 0, 255), (0, 255, 255), (255, 255, 255),
        ]
        if 0 <= index < 16:
            return base[index]
        if 16 <= index < 232:
            n = index - 16
            levels = (0, 95, 135, 175, 215, 255)
            return (levels[(n // 36) % 6], levels[(n // 6) % 6], levels[n % 6])
        if 232 <= index < 256:
            v = 8 + (index - 232) * 10
            return (v, v, v)
        return None

    def _reply_color(self, code: str, rgb) -> None:
        r, g, b = (max(0, min(255, int(v))) for v in rgb)
        self.responses += (
            f"\x1b]{code};rgb:{r * 257:04x}/{g * 257:04x}/{b * 257:04x}\x1b\\"
        ).encode()

    def _dispatch_dcs(self, data: str) -> None:
        # XTGETTCAP: DCS + q <hex nazwy> ST -> odpowiadamy „nieobsługiwane”
        if data.startswith("+q"):
            for part in data[2:].split(";"):
                part = part.strip().lower()
                if part and len(part) <= 64 and all(c in "0123456789abcdef" for c in part):
                    self.responses += f"\x1bP0+r{part}\x1b\\".encode()

    def _c1(self, ch: str) -> None:
        if ch == "\x9b":  # 8-bitowe CSI
            self._state = "csi"
            self._csi_params = ""
            self._csi_inter = ""
        elif ch == "\x9d":  # 8-bitowe OSC
            self._state = "osc"
            self._osc_buf = ""
        # pozostałe C1 ignorujemy

    # ------------------------------------------------------------------ sterujące
    def _control(self, ch: str) -> None:
        buf = self.active
        if ch == "\r":
            buf.cx = 0
            buf.wrapnext = False
            self._last_row = None
        elif ch in ("\n", "\v", "\f"):
            self._index()
            if self.newline_mode:
                buf.cx = 0
            buf.wrapnext = False
            self._last_row = None
        elif ch == "\b":
            buf.wrapnext = False
            if buf.cx > 0:
                buf.cx -= 1
            self._last_row = None
        elif ch == "\t":
            self._tab_forward(1)
        elif ch == "\a":
            if self.on_bell:
                self.on_bell()
        elif ch == "\x0e":  # SO
            self.charset_gl = 1
        elif ch == "\x0f":  # SI
            self.charset_gl = 0

    def _index(self) -> None:
        buf = self.active
        if buf.cy == buf.scroll_bottom:
            self._scroll_up(1)
        elif buf.cy < self.rows - 1:
            buf.cy += 1

    def _back_index(self) -> None:
        buf = self.active
        if buf.cy == buf.scroll_top:
            self._scroll_down(1)
        elif buf.cy > 0:
            buf.cy -= 1

    def _push_history(self, row: Row) -> None:
        self.scrollback.append(row)
        self.history_pushes += 1
        limit = self.max_scrollback
        if len(self.scrollback) > limit + 128:
            trim = len(self.scrollback) - limit
            del self.scrollback[:trim]
            self.history_trimmed += trim

    def _scroll_up(self, n: int = 1) -> None:
        buf = self.active
        top, bottom = buf.scroll_top, buf.scroll_bottom
        n = max(0, min(n, bottom - top + 1))
        if not n:
            return
        full = top == 0 and bottom == self.rows - 1
        if full and buf is self.primary:
            for _ in range(n):
                self._push_history(buf.rows.pop(0))
            buf.rows.extend(Row(self.cols) for _ in range(n))
        else:
            region = buf.rows[top:bottom + 1]
            del region[:n]
            region.extend(Row(self.cols) for _ in range(n))
            buf.rows[top:bottom + 1] = region

    def _scroll_down(self, n: int = 1) -> None:
        buf = self.active
        top, bottom = buf.scroll_top, buf.scroll_bottom
        n = max(0, min(n, bottom - top + 1))
        if not n:
            return
        region = buf.rows[top:bottom + 1]
        del region[len(region) - n:]
        region[0:0] = [Row(self.cols) for _ in range(n)]
        buf.rows[top:bottom + 1] = region

    def _tab_forward(self, n: int = 1) -> None:
        buf = self.active
        cx = buf.cx
        for _ in range(n):
            nxt = self.cols - 1
            for stop in self.tabs:
                if stop > cx:
                    nxt = stop
                    break
            cx = min(nxt, self.cols - 1)
        buf.cx = cx
        buf.wrapnext = False
        self._last_row = None

    def _tab_backward(self, n: int = 1) -> None:
        buf = self.active
        cx = buf.cx
        for _ in range(n):
            prev = 0
            for stop in self.tabs:
                if stop < cx:
                    prev = stop
                else:
                    break
            cx = prev
        buf.cx = cx
        buf.wrapnext = False
        self._last_row = None

    # ------------------------------------------------------------------ znaki
    def _erase_attr(self) -> tuple:
        bg = self.cur_attr[1]
        if bg is None:
            return DEFAULT_ATTR
        return (None, bg, 0)

    def _normalize_row(self, row: Row, repair_attr: tuple = DEFAULT_ATTR) -> None:
        cols = self.cols
        i = 0
        while i < cols:
            w = row.width[i]
            if w == 2:
                if i + 1 < cols and row.width[i + 1] == 0:
                    i += 2
                    continue
                row.text[i] = " "
                row.width[i] = 1
                row.attr[i] = repair_attr
                i += 1
            elif w == 0:
                row.text[i] = " "
                row.width[i] = 1
                row.attr[i] = repair_attr
                i += 1
            else:
                if w != 1:
                    row.width[i] = 1
                i += 1

    def _erase_cells(self, row: Row, start: int, end: int, attr: tuple) -> None:
        start = max(0, start)
        end = min(self.cols, end)
        for i in range(start, end):
            row.text[i] = " "
            row.width[i] = 1
            row.attr[i] = attr
        self._normalize_row(row, attr)

    def _clear_wide_overlap(self, row: Row, c: int, w: int) -> None:
        for col in range(c, min(c + w, self.cols)):
            if row.width[col] == 0 and col > 0:
                row.text[col - 1] = " "
                row.width[col - 1] = 1
                row.attr[col - 1] = DEFAULT_ATTR
            elif row.width[col] == 2 and col + 1 < self.cols:
                row.text[col + 1] = " "
                row.width[col + 1] = 1
                row.attr[col + 1] = DEFAULT_ATTR
                row.width[col] = 1

    def _insert_blank_cells(self, row: Row, c: int, n: int) -> None:
        cols = self.cols
        if n <= 0 or c >= cols:
            return
        n = min(n, cols - c)
        if c > 0 and row.width[c] == 0:
            row.text[c - 1] = " "
            row.width[c - 1] = 1
            row.attr[c - 1] = DEFAULT_ATTR
        for i in range(cols - 1, c + n - 1, -1):
            row.text[i] = row.text[i - n]
            row.width[i] = row.width[i - n]
            row.attr[i] = row.attr[i - n]
        for i in range(c, c + n):
            row.text[i] = " "
            row.width[i] = 1
            row.attr[i] = DEFAULT_ATTR
        self._normalize_row(row)

    def _put_printable(self, ch: str) -> None:
        o = ord(ch)
        cs = self.charset_g0 if self.charset_gl == 0 else self.charset_g1
        if cs == "0" and 0x5F <= o <= 0x7E:
            ch = DEC_GRAPHICS.get(ch, ch)
            o = ord(ch)

        if is_extend(ch):
            self._extend_last(ch)
            return

        if _is_regional(o) and self._last_is_single_ri():
            if self._append_and_widen(ch):
                return

        if self._last_ends_with_zwj():
            self._append_to_last(ch)
            return

        w = char_width(ch)
        if w == 0:
            return
        self._last_printed = ch
        self._print_cell(ch, w)

    def _put_ascii_run(self, run: str) -> None:
        """Szybkie wpisywanie ciągu drukowalnego ASCII (bez ESC/UTF-8/insert)."""
        buf = self.active
        cols = self.cols
        attr = self.cur_attr
        autowrap = self.autowrap
        rows = buf.rows
        cx = buf.cx
        cy = buf.cy
        wrapnext = buf.wrapnext
        last_row = self._last_row
        last_col = self._last_col
        scroll_bottom = buf.scroll_bottom
        total = len(run)
        pos = 0
        ones_cache = {}
        while pos < total:
            if wrapnext:
                if autowrap:
                    rows[cy].wrapped = True
                    if cy == scroll_bottom:
                        buf.cx = cx
                        buf.cy = cy
                        self._index()
                        cy = buf.cy
                        rows = buf.rows
                        scroll_bottom = buf.scroll_bottom
                    else:
                        cy += 1
                        buf.cy = cy
                    cx = 0
                    wrapnext = False
                    last_row = None
                else:
                    wrapnext = False
            row = rows[cy]
            avail = cols - cx
            take = total - pos
            if take > avail:
                take = avail
            # szybki zapis całego fragmentu, gdy w komórkach nie ma szerokich znaków
            if row.width[cx:cx + take].count(1) == take:
                chunk = run[pos:pos + take]
                ones = ones_cache.get(take)
                if ones is None:
                    ones = [1] * take
                    ones_cache[take] = ones
                row.text[cx:cx + take] = list(chunk)
                row.width[cx:cx + take] = ones
                row.attr[cx:cx + take] = [attr] * take
                last_row = row
                last_col = cx + take - 1
                pos += take
                if cx + take < cols:
                    cx += take
                    wrapnext = False
                else:
                    cx = cols - 1
                    if autowrap:
                        wrapnext = True
                continue
            # pojedyncza komórka (szeroki znak / insert / uszkodzony wiersz)
            ch = run[pos]
            pos += 1
            if row.width[cx] != 1:
                self._clear_wide_overlap(row, cx, 1)
            row.text[cx] = ch
            row.width[cx] = 1
            row.attr[cx] = attr
            last_row = row
            last_col = cx
            if cx + 1 < cols:
                cx += 1
                wrapnext = False
            elif autowrap:
                wrapnext = True
        buf.cx = cx
        buf.cy = cy
        buf.wrapnext = wrapnext
        self._last_row = last_row
        self._last_col = last_col
        self._last_printed = run[-1]

    def _last_ends_with_zwj(self) -> bool:
        row = self._last_row
        if row is None:
            return False
        return row.text[self._last_col].endswith("\u200d")

    def _last_is_single_ri(self) -> bool:
        row = self._last_row
        if row is None:
            return False
        t = row.text[self._last_col]
        return len(t) == 1 and _is_regional(ord(t))

    def _append_to_last(self, ch: str) -> None:
        row = self._last_row
        if row is not None:
            row.text[self._last_col] += ch

    def _extend_last(self, ch: str) -> None:
        row = self._last_row
        if row is None:
            # fallback: dopisz do komórki na lewo od kursora
            buf = self.active
            row = buf.rows[buf.cy]
            c = buf.cx if buf.wrapnext else buf.cx - 1
            if c < 0:
                return
            while c >= 0 and row.width[c] == 0:
                c -= 1
            if c < 0 or row.width[c] not in (1, 2):
                return
            self._last_row = row
            self._last_col = c
        else:
            c = self._last_col
        row.text[c] += ch
        if ch == "\ufe0f":
            self._try_widen(c)

    def _adjust_cursor_after_widen(self, c: int) -> None:
        buf = self.active
        row = self._last_row
        if row is None or buf.rows[buf.cy] is not row:
            return
        if buf.cx == c + 1:
            if c + 2 >= self.cols:
                buf.cx = c
                buf.wrapnext = True
            else:
                buf.cx = c + 2
                buf.wrapnext = False

    def _try_widen(self, c: int) -> bool:
        row = self._last_row
        if row is None or row.width[c] != 1:
            return False
        if c + 1 >= self.cols or row.width[c + 1] == 0:
            return False
        if not _is_emoji_base(ord(row.text[c][0])):
            return False
        row.width[c] = 2
        row.text[c + 1] = ""
        row.width[c + 1] = 0
        row.attr[c + 1] = row.attr[c]
        self._adjust_cursor_after_widen(c)
        return True

    def _append_and_widen(self, ch: str) -> bool:
        row = self._last_row
        if row is None:
            return False
        c = self._last_col
        if row.width[c] != 1 or c + 1 >= self.cols or row.width[c + 1] == 0:
            return False
        row.text[c] += ch
        row.width[c] = 2
        row.text[c + 1] = ""
        row.width[c + 1] = 0
        row.attr[c + 1] = row.attr[c]
        self._adjust_cursor_after_widen(c)
        return True

    def _print_cell(self, ch: str, w: int) -> None:
        buf = self.active
        if buf.wrapnext:
            if self.autowrap:
                buf.rows[buf.cy].wrapped = True
                self._index()
                buf.cx = 0
                buf.wrapnext = False
                self._last_row = None
            else:
                buf.wrapnext = False

        if w == 2 and buf.cx == self.cols - 1:
            if self.autowrap:
                row = buf.rows[buf.cy]
                self._erase_cells(row, buf.cx, self.cols, self._erase_attr())
                row.wrapped = True
                self._index()
                buf.cx = 0
                buf.wrapnext = False
                self._last_row = None
            else:
                buf.cx = max(0, self.cols - 2)

        row = buf.rows[buf.cy]
        c = buf.cx
        if self.insert_mode:
            self._insert_blank_cells(row, c, w)
        else:
            self._clear_wide_overlap(row, c, w)

        row.text[c] = ch
        row.width[c] = w
        row.attr[c] = self.cur_attr
        if w == 2:
            row.text[c + 1] = ""
            row.width[c + 1] = 0
            row.attr[c + 1] = self.cur_attr

        self._last_row = row
        self._last_col = c

        if c + w < self.cols:
            buf.cx = c + w
            buf.wrapnext = False
        else:
            if w == 1:
                buf.cx = c
            else:
                buf.cx = c
            if self.autowrap:
                buf.wrapnext = True
            else:
                buf.cx = min(self.cols - 1, c + w - 1)

    # ---------------------------------------------------------------- ESC / CSI
    def _esc(self, ch: str) -> None:
        self._state = "ground"
        if ch == "[":
            self._state = "csi"
            self._csi_params = ""
            self._csi_inter = ""
        elif ch == "]":
            self._state = "osc"
            self._osc_buf = ""
        elif ch in ("P", "^", "_", "X"):
            self._state = "string"
            self._dcs_buf = ""
        elif ch in ("(", ")", "*", "+"):
            self._charset_target = {"(": 0, ")": 1, "*": 2, "+": 3}[ch]
            self._state = "charset"
        elif ch == "#":
            self._state = "esc_hash"
        elif ch == "%":
            self._state = "consume_one"
        elif ch == "7":
            self._save_cursor()
        elif ch == "8":
            self._restore_cursor()
        elif ch == "D":
            self._index()
        elif ch == "E":
            self._index()
            self.active.cx = 0
            self.active.wrapnext = False
            self._last_row = None
        elif ch == "M":
            self._back_index()
        elif ch == "H":
            if self.active.cx not in self.tabs:
                self.tabs.append(self.active.cx)
                self.tabs.sort()
        elif ch == "c":
            self.reset()
        elif ch == "=":
            self.app_keypad = True
        elif ch == ">":
            self.app_keypad = False
        elif ch == "Z":
            self.responses += b"\x1b[?62;22c"
        elif ch == "\x1b":
            self._state = "esc"
        elif ord(ch) < 0x20:
            self._control(ch)
            self._state = "esc"

    def _save_cursor(self) -> None:
        buf = self.active
        buf.saved = (buf.cx, buf.cy, buf.wrapnext, self.cur_attr, self.origin_mode)

    def _restore_cursor(self) -> None:
        buf = self.active
        saved = buf.saved
        if saved is None:
            buf.cx = 0
            buf.cy = 0
            buf.wrapnext = False
            self.cur_attr = DEFAULT_ATTR
            self.origin_mode = False
        else:
            cx, cy, wrapnext, attr, origin = saved
            self.cur_attr = attr
            self.origin_mode = origin
            buf.cx = max(0, min(self.cols - 1, cx))
            buf.cy = max(0, min(self.rows - 1, cy))
            buf.wrapnext = wrapnext
        self._last_row = None

    def _cursor_home(self) -> None:
        buf = self.active
        if self.origin_mode:
            buf.cy = buf.scroll_top
            buf.cx = 0
        else:
            buf.cy = 0
            buf.cx = 0
        buf.wrapnext = False
        self._last_row = None

    def _cursor_up(self, n: int) -> None:
        buf = self.active
        if buf.scroll_top <= buf.cy <= buf.scroll_bottom:
            buf.cy = max(buf.scroll_top, buf.cy - n)
        else:
            buf.cy = max(0, buf.cy - n)
        buf.wrapnext = False
        self._last_row = None

    def _cursor_down(self, n: int) -> None:
        buf = self.active
        if buf.scroll_top <= buf.cy <= buf.scroll_bottom:
            buf.cy = min(buf.scroll_bottom, buf.cy + n)
        else:
            buf.cy = min(self.rows - 1, buf.cy + n)
        buf.wrapnext = False
        self._last_row = None

    def _cursor_to(self, row0: int, col0: int) -> None:
        buf = self.active
        if self.origin_mode:
            buf.cy = max(buf.scroll_top, min(buf.scroll_bottom, buf.scroll_top + row0))
        else:
            buf.cy = max(0, min(self.rows - 1, row0))
        buf.cx = max(0, min(self.cols - 1, col0))
        buf.wrapnext = False
        self._last_row = None

    def _erase_line(self, mode: int) -> None:
        buf = self.active
        row = buf.rows[buf.cy]
        attr = self._erase_attr()
        if mode == 0:
            start, end = buf.cx, self.cols
        elif mode == 1:
            start, end = 0, buf.cx + 1
        else:
            start, end = 0, self.cols
        self._erase_cells(row, start, end, attr)
        if start == 0 and end == self.cols:
            row.wrapped = False
        buf.wrapnext = False
        self._last_row = None

    def _erase_display(self, mode: int) -> None:
        buf = self.active
        attr = self._erase_attr()
        if mode == 3:
            self.clear_scrollback()
            return
        if mode == 0:
            self._erase_cells(buf.rows[buf.cy], buf.cx, self.cols, attr)
            for y in range(buf.cy + 1, self.rows):
                buf.rows[y] = Row(self.cols, attr)
        elif mode == 1:
            for y in range(0, buf.cy):
                buf.rows[y] = Row(self.cols, attr)
            self._erase_cells(buf.rows[buf.cy], 0, buf.cx + 1, attr)
        elif mode == 2:
            for y in range(self.rows):
                buf.rows[y] = Row(self.cols, attr)
        buf.wrapnext = False
        self._last_row = None

    def _insert_lines(self, n: int) -> None:
        buf = self.active
        if not (buf.scroll_top <= buf.cy <= buf.scroll_bottom):
            return
        n = max(1, n)
        region = buf.rows[buf.cy:buf.scroll_bottom + 1]
        n = min(n, len(region))
        new_region = [Row(self.cols) for _ in range(n)] + region[:len(region) - n]
        buf.rows[buf.cy:buf.scroll_bottom + 1] = new_region
        buf.cx = 0
        buf.wrapnext = False
        self._last_row = None

    def _delete_lines(self, n: int) -> None:
        buf = self.active
        if not (buf.scroll_top <= buf.cy <= buf.scroll_bottom):
            return
        n = max(1, n)
        region = buf.rows[buf.cy:buf.scroll_bottom + 1]
        n = min(n, len(region))
        region = region[n:] + [Row(self.cols) for _ in range(n)]
        buf.rows[buf.cy:buf.scroll_bottom + 1] = region
        buf.cx = 0
        buf.wrapnext = False
        self._last_row = None

    def _set_scroll_region(self, top1: int, bottom1) -> None:
        top = top1 - 1
        bottom = (self.rows if bottom1 is None else bottom1) - 1
        bottom = min(bottom, self.rows - 1)
        if top < 0 or top >= bottom:
            return
        buf = self.active
        buf.scroll_top = top
        buf.scroll_bottom = bottom
        self._cursor_home()

    def _decaln(self) -> None:
        for row in self.active.rows:
            for i in range(self.cols):
                row.text[i] = "E"
                row.width[i] = 1
                row.attr[i] = DEFAULT_ATTR
            row.wrapped = False
        self._cursor_home()

    # ------------------------------------------------------------------- tryby
    def _set_alt_screen(self, enable: bool, save_cursor: bool = False,
                        clear_on_exit: bool = False) -> None:
        if enable == self.alt_active:
            if enable and not save_cursor:
                return
            if enable and save_cursor:
                pass
            else:
                return
        if enable:
            if save_cursor:
                self._save_cursor()
            self.alt_active = True
            self.alt = Buffer(self.rows, self.cols)
        else:
            self.alt_active = False
            # zabezpieczenie: aplikacja mogła zginąć w trakcie klatki DEC 2026
            self.sync_output = False
            if clear_on_exit:
                self.alt = Buffer(self.rows, self.cols)
            if save_cursor:
                self._restore_cursor()
        self._last_row = None

    def _set_mode(self, mode: int, enable: bool, private: bool) -> None:
        if private:
            if mode == 1:
                self.app_cursor = enable
            elif mode == 6:
                self.origin_mode = enable
                self._cursor_home()
            elif mode == 7:
                self.autowrap = enable
                if not enable:
                    self.active.wrapnext = False
            elif mode == 12:
                self.cursor_blink = enable
            elif mode == 25:
                self.cursor_visible = enable
            elif mode in (47, 1047, 1049):
                self._set_alt_screen(enable,
                                     save_cursor=(mode == 1049),
                                     clear_on_exit=(mode in (1047, 1049)))
            elif mode == 1048:
                if enable:
                    self._save_cursor()
                else:
                    self._restore_cursor()
            elif mode == 1000:
                if enable:
                    self.mouse_mode = 1000
                elif self.mouse_mode == 1000:
                    self.mouse_mode = 0
            elif mode in (1002, 1003):
                if enable:
                    self.mouse_mode = mode
                elif self.mouse_mode == mode:
                    self.mouse_mode = 0
            elif mode == 1004:
                self.focus_events = enable
            elif mode == 1006:
                self.mouse_sgr = enable
            elif mode == 2004:
                self.bracketed_paste = enable
            elif mode == 2026:
                self.sync_output = enable
            elif mode == 2027:
                self.grapheme_clustering = enable
            elif mode == 9:
                if enable:
                    self.mouse_mode = 1000
                elif self.mouse_mode == 1000:
                    self.mouse_mode = 0
        else:
            if mode == 4:
                self.insert_mode = enable
            elif mode == 20:
                self.newline_mode = enable

    def _mode_state(self, mode: int, private: bool) -> int:
        """1 = włączony, 2 = wyłączony, 0 = nierozpoznany (DECRQM)."""
        if private:
            known = {
                1: self.app_cursor, 6: self.origin_mode, 7: self.autowrap,
                12: self.cursor_blink, 25: self.cursor_visible,
                47: self.alt_active, 1047: self.alt_active,
                1049: self.alt_active, 1004: self.focus_events,
                1006: self.mouse_sgr, 2004: self.bracketed_paste,
                2026: self.sync_output, 2027: self.grapheme_clustering,
            }
            if mode in known:
                return 1 if known[mode] else 2
            if mode in (1000, 1002, 1003, 9):
                return 1 if self.mouse_mode == (1000 if mode == 9 else mode) else 2
            return 0
        known = {4: self.insert_mode, 20: self.newline_mode}
        if mode in known:
            return 1 if known[mode] else 2
        return 0

    def _soft_reset(self) -> None:
        self.cur_attr = DEFAULT_ATTR
        self.cursor_visible = True
        self.origin_mode = False
        self.autowrap = True
        self.insert_mode = False
        self.newline_mode = False
        self.app_cursor = False
        self.app_keypad = False
        self.cursor_shape = 0
        self.cursor_blink = True
        buf = self.active
        buf.scroll_top = 0
        buf.scroll_bottom = self.rows - 1
        buf.wrapnext = False
        self._last_row = None

    def reset(self) -> None:
        """RIS (ESC c) — pełny reset terminala."""
        removed = len(self.scrollback)
        self.scrollback.clear()
        self.history_trimmed += removed
        self.primary = Buffer(self.rows, self.cols)
        self.alt = Buffer(self.rows, self.cols)
        self.alt_active = False
        self.cur_attr = DEFAULT_ATTR
        self.autowrap = True
        self.origin_mode = False
        self.insert_mode = False
        self.newline_mode = False
        self.cursor_visible = True
        self.cursor_shape = 0
        self.cursor_blink = True
        self.app_cursor = False
        self.app_keypad = False
        self.bracketed_paste = False
        self.focus_events = False
        self.mouse_mode = 0
        self.mouse_sgr = False
        self.sync_output = False
        self.grapheme_clustering = False
        self.modify_other_keys = 0
        self.charset_g0 = "B"
        self.charset_g1 = "B"
        self.charset_gl = 0
        self.tabs = list(range(DEFAULT_TAB, self.cols, DEFAULT_TAB))
        self._last_row = None
        self._state = "ground"

    def clear_scrollback(self) -> None:
        n = len(self.scrollback)
        if n:
            self.scrollback.clear()
            self.history_trimmed += n

    def _set_cursor_style(self, style: int) -> None:
        if style == 0:
            style = 1
        # 1,3,5 migają; 2,4,6 stabilne
        self.cursor_blink = style in (1, 3, 5)
        if style in (1, 2):
            self.cursor_shape = 0
        elif style in (3, 4):
            self.cursor_shape = 1
        else:
            self.cursor_shape = 2

    # -------------------------------------------------------------------- SGR
    @staticmethod
    def _colon_color(parts):
        if not parts:
            return None
        mode = parts[0]
        if mode == "5":
            if len(parts) >= 2:
                try:
                    return max(0, min(255, int(parts[1])))
                except ValueError:
                    return None
            return None
        if mode == "2":
            vals = parts[1:]
            while vals and vals[0] == "":
                vals = vals[1:]
            if len(vals) > 3:
                vals = vals[-3:]
            if len(vals) == 3:
                try:
                    return tuple(max(0, min(255, int(v))) for v in vals)
                except ValueError:
                    return None
        return None

    def _sgr(self, raw: str) -> None:
        # szybkie ścieżki dla najczęstszych kodów (truecolor z OpenCode, reset, bold)
        if raw == "" or raw == "0":
            self.cur_attr = DEFAULT_ATTR
            return
        if raw == "1":
            fg, bg, flags = self.cur_attr
            self.cur_attr = (fg, bg, flags | BOLD)
            return
        if raw.startswith("38;2;") or raw.startswith("48;2;"):
            parts = raw[5:].split(";")
            if len(parts) == 3:
                try:
                    r = int(parts[0]); g = int(parts[1]); b = int(parts[2])
                except ValueError:
                    pass
                else:
                    color = (0 if r < 0 else 255 if r > 255 else r,
                             0 if g < 0 else 255 if g > 255 else g,
                             0 if b < 0 else 255 if b > 255 else b)
                    fg, bg, flags = self.cur_attr
                    if raw[0] == "3":
                        fg = color
                    else:
                        bg = color
                    self.cur_attr = (fg, bg, flags)
                    return
        if raw == "22":
            fg, bg, flags = self.cur_attr
            self.cur_attr = (fg, bg, flags & ~(BOLD | DIM))
            return
        if raw == "39":
            fg, bg, flags = self.cur_attr
            self.cur_attr = (None, bg, flags)
            return
        if raw == "49":
            fg, bg, flags = self.cur_attr
            self.cur_attr = (fg, None, flags)
            return
        tokens = raw.split(";")
        fg, bg, flags = self.cur_attr
        i = 0
        nt = len(tokens)
        while i < nt:
            tok = tokens[i]
            i += 1
            if ":" in tok:
                parts = tok.split(":")
                try:
                    code = int(parts[0] or "0")
                except ValueError:
                    continue
                if code in (38, 48):
                    color = self._colon_color(parts[1:])
                    if color is not None:
                        if code == 38:
                            fg = color
                        else:
                            bg = color
                elif code == 4:
                    sub = 1
                    if len(parts) > 1 and parts[1].isdigit():
                        sub = int(parts[1])
                    flags &= ~(UNDERLINE | DOUBLE_UNDERLINE)
                    if sub == 2:
                        flags |= DOUBLE_UNDERLINE
                    elif sub != 0:
                        flags |= UNDERLINE
                continue
            try:
                code = int(tok) if tok else 0
            except ValueError:
                continue
            if code == 0:
                fg = bg = None
                flags = 0
            elif code == 1:
                flags |= BOLD
            elif code == 2:
                flags |= DIM
            elif code == 3:
                flags |= ITALIC
            elif code == 4:
                flags |= UNDERLINE
            elif code in (5, 6):
                flags |= BLINK
            elif code == 7:
                flags |= INVERSE
            elif code == 8:
                flags |= HIDDEN
            elif code == 9:
                flags |= STRIKE
            elif code == 21:
                flags &= ~UNDERLINE
                flags |= DOUBLE_UNDERLINE
            elif code == 22:
                flags &= ~(BOLD | DIM)
            elif code == 23:
                flags &= ~ITALIC
            elif code == 24:
                flags &= ~(UNDERLINE | DOUBLE_UNDERLINE)
            elif code == 25:
                flags &= ~BLINK
            elif code == 27:
                flags &= ~INVERSE
            elif code == 28:
                flags &= ~HIDDEN
            elif code == 29:
                flags &= ~STRIKE
            elif 30 <= code <= 37:
                fg = code - 30
            elif code == 39:
                fg = None
            elif 40 <= code <= 47:
                bg = code - 40
            elif code == 49:
                bg = None
            elif 90 <= code <= 97:
                fg = code - 90 + 8
            elif 100 <= code <= 107:
                bg = code - 100 + 8
            elif code in (38, 48, 58):
                if i >= nt:
                    continue
                mode = tokens[i]
                i += 1
                if mode == "5":
                    if i < nt:
                        try:
                            n = max(0, min(255, int(tokens[i])))
                        except ValueError:
                            n = 0
                        i += 1
                        if code == 38:
                            fg = n
                        elif code == 48:
                            bg = n
                elif mode == "2":
                    rgb = []
                    for _ in range(3):
                        if i < nt:
                            try:
                                v = max(0, min(255, int(tokens[i])))
                            except ValueError:
                                v = 0
                            rgb.append(v)
                            i += 1
                        else:
                            rgb.append(0)
                    color = tuple(rgb)
                    if code == 38:
                        fg = color
                    elif code == 48:
                        bg = color
            # pozostałe kody ignorowane
        self.cur_attr = (fg, bg, flags)

    # ------------------------------------------------------------------- OSC
    def _dispatch_osc(self) -> None:
        data = self._osc_buf
        self._osc_buf = ""
        if ";" in data:
            cmd, rest = data.split(";", 1)
        else:
            cmd, rest = data, ""
        if cmd in ("0", "2"):
            self.title = rest
            if self.on_title:
                self.on_title(rest)
        elif cmd in ("10", "11", "12"):
            if rest.strip() == "?":
                if cmd == "10":
                    self._reply_color("10", self.default_fg)
                elif cmd == "11":
                    self._reply_color("11", self.default_bg)
                else:
                    self._reply_color("12", self.default_cursor)
        elif cmd == "4":
            # OSC 4 ; idx ; ? — zapytanie o kolor z palety
            parts = rest.split(";")
            i = 0
            while i + 1 < len(parts):
                try:
                    idx = int(parts[i].strip())
                except ValueError:
                    i += 2
                    continue
                if parts[i + 1].strip() == "?":
                    rgb = self.palette_rgb(idx)
                    if rgb is not None:
                        r, g, b = rgb
                        self.responses += (
                            f"\x1b]4;{idx};rgb:{r * 257:04x}/{g * 257:04x}/{b * 257:04x}\x1b\\"
                        ).encode()
                i += 2
        elif cmd == "7":
            self.cwd = rest
        elif cmd == "7788":
            # prywatne żądanie Termiiiinala: otwórz klikalny widok drzewa
            if self.on_tree_request:
                self.on_tree_request(rest)
        elif cmd == "7790":
            if self.on_theme_set:
                self.on_theme_set(rest.strip())
        elif cmd == "7791":
            if self.on_theme_picker:
                self.on_theme_picker()
        elif cmd == "7792":
            if self.on_config_request:
                self.on_config_request()
        elif cmd == "52":
            try:
                parts = rest.split(";", 1)
                if len(parts) == 2 and parts[1]:
                    raw = base64.b64decode(parts[1])
                    text = raw.decode("utf-8", "replace")
                    if self.on_osc52:
                        self.on_osc52(text)
            except Exception:
                pass

    # --------------------------------------------------------------- CSI
    def _csi_dispatch(self, final: str) -> None:
        raw = self._csi_params
        inter = self._csi_inter
        self._csi_params = ""
        self._csi_inter = ""

        prefix = ""
        if raw[:1] in ("?", ">", "<", "=", "!"):
            prefix = raw[0]
            raw = raw[1:]
        params = raw.split(";") if raw != "" else []

        def to_int(s: str, default: int = 0) -> int:
            if s == "":
                return default
            try:
                return int(s.split(":")[0])
            except ValueError:
                return default

        def p(i: int, default: int = 0) -> int:
            return to_int(params[i], default) if i < len(params) else default

        def arg(i: int, default: int = 1) -> int:
            v = p(i, 0)
            return v if v > 0 else default

        # ---------------- prywatne (DEC) ----------------
        if prefix == "?":
            if final in ("h", "l"):
                enable = final == "h"
                for tok in params[:MAX_PARAMS]:
                    v = to_int(tok, 0)
                    if v:
                        self._set_mode(v, enable, True)
                return
            if final == "J":
                self._erase_display(p(0, 0))
                return
            if final == "K":
                self._erase_line(p(0, 0))
                return
            if final == "n":
                mode = p(0, 0)
                if mode == 6:
                    buf = self.active
                    row = buf.cy + 1 - (buf.scroll_top if self.origin_mode else 0)
                    col = buf.cx + 1
                    self.responses += f"\x1b[?{max(1, row)};{max(1, col)}R".encode()
                return
            if final == "p" and inter == "$":
                mode = p(0, 0)
                self.responses += f"\x1b[?{mode};{self._mode_state(mode, True)}$y".encode()
                return
            if final == "s":
                self._save_cursor()
                return
            if final == "r":
                self._restore_cursor()
                return
            if final == "u":
                # zapytanie o protokół klawiatury Kitty — nie obsługujemy
                self.responses += b"\x1b[?0u"
                return
            return

        if prefix == ">":
            if final == "c":
                self.responses += b"\x1b[>0;10;1c"
            elif final == "q":
                # XTVERSION -> DCS >| nazwa(wersja) ST
                self.responses += f"\x1bP>|Termiiiinal({VERSION})\x1b\\".encode()
            elif final == "m":
                # xterm modifyOtherKeys: CSI > 4 ; Pv m
                if p(0, 0) == 4:
                    self.modify_other_keys = max(0, min(2, p(1, 0)))
            return

        if prefix == "!":
            if final == "p":
                self._soft_reset()
            return

        if prefix in ("<", "="):
            return

        # ---------------- ze znakami pośrednimi ----------------
        if inter == " " and final == "q":
            self._set_cursor_style(p(0, 0))
            return
        if inter == "$" and final == "p":
            mode = p(0, 0)
            self.responses += f"\x1b[{mode};{self._mode_state(mode, False)}$y".encode()
            return
        if inter == "!" and final == "p":
            self._soft_reset()
            return
        if inter:
            return

        # ---------------- zwykłe ----------------
        if final == "m":
            self._sgr(raw)
        elif final == "A":
            self._cursor_up(arg(0))
        elif final == "B":
            self._cursor_down(arg(0))
        elif final == "C":
            buf = self.active
            buf.cx = min(self.cols - 1, buf.cx + arg(0))
            buf.wrapnext = False
            self._last_row = None
        elif final == "D":
            buf = self.active
            buf.cx = max(0, buf.cx - arg(0))
            buf.wrapnext = False
            self._last_row = None
        elif final == "E":
            self._cursor_down(arg(0))
            self.active.cx = 0
        elif final == "F":
            self._cursor_up(arg(0))
            self.active.cx = 0
        elif final == "G" or final == "`":
            buf = self.active
            buf.cx = max(0, min(self.cols - 1, arg(0) - 1))
            buf.wrapnext = False
            self._last_row = None
        elif final == "H" or final == "f":
            self._cursor_to(arg(0) - 1, arg(1) - 1)
        elif final == "I":
            self._tab_forward(arg(0))
        elif final == "Z":
            self._tab_backward(arg(0))
        elif final == "J":
            self._erase_display(p(0, 0))
        elif final == "K":
            self._erase_line(p(0, 0))
        elif final == "L":
            self._insert_lines(arg(0))
        elif final == "M":
            self._delete_lines(arg(0))
        elif final == "P":
            buf = self.active
            row = buf.rows[buf.cy]
            c = buf.cx
            n = min(arg(0), self.cols - c)
            for j in range(c, self.cols - n):
                row.text[j] = row.text[j + n]
                row.width[j] = row.width[j + n]
                row.attr[j] = row.attr[j + n]
            for j in range(self.cols - n, self.cols):
                row.text[j] = " "
                row.width[j] = 1
                row.attr[j] = DEFAULT_ATTR
            self._normalize_row(row)
            self._last_row = None
        elif final == "@":
            buf = self.active
            self._insert_blank_cells(buf.rows[buf.cy], buf.cx, arg(0))
            self._last_row = None
        elif final == "X":
            buf = self.active
            c = buf.cx
            n = min(arg(0), self.cols - c)
            self._erase_cells(buf.rows[buf.cy], c, c + n, self._erase_attr())
            self._last_row = None
        elif final == "S":
            self._scroll_up(arg(0))
        elif final == "T":
            if len(params) <= 1:
                self._scroll_down(arg(0))
        elif final == "b":
            if self._last_printed:
                for _ in range(min(arg(0), 10000)):
                    self._put_printable(self._last_printed)
        elif final == "c":
            self.responses += b"\x1b[?62;22c"
        elif final == "d":
            buf = self.active
            r = arg(0) - 1
            if self.origin_mode:
                buf.cy = max(buf.scroll_top, min(buf.scroll_bottom, buf.scroll_top + r))
            else:
                buf.cy = max(0, min(self.rows - 1, r))
            buf.wrapnext = False
            self._last_row = None
        elif final == "e":
            self._cursor_down(arg(0))
        elif final == "g":
            mode = p(0, 0)
            if mode == 0:
                if self.active.cx in self.tabs:
                    self.tabs.remove(self.active.cx)
            elif mode == 3:
                self.tabs = []
        elif final == "h" or final == "l":
            enable = final == "h"
            for tok in params[:MAX_PARAMS]:
                v = to_int(tok, 0)
                if v:
                    self._set_mode(v, enable, False)
        elif final == "n":
            mode = p(0, 0)
            if mode == 5:
                self.responses += b"\x1b[0n"
            elif mode == 6:
                buf = self.active
                row = buf.cy + 1 - (buf.scroll_top if self.origin_mode else 0)
                col = buf.cx + 1
                self.responses += f"\x1b[{max(1, row)};{max(1, col)}R".encode()
        elif final == "r":
            self._set_scroll_region(arg(0, 1), p(1, 0) or None)
        elif final == "s":
            self._save_cursor()
        elif final == "u":
            self._restore_cursor()
        elif final == "t":
            op = p(0, 0)
            if op == 14:
                # rozmiar okna w pikselach: CSI 4 ; wysokość ; szerokość t
                self.responses += f"\x1b[4;{int(self.pixel_height)};{int(self.pixel_width)}t".encode()
            elif op == 16:
                # rozmiar komórki w pikselach: CSI 6 ; wysokość ; szerokość t
                self.responses += f"\x1b[6;{int(self.cell_pixel_height)};{int(self.cell_pixel_width)}t".encode()
            elif op == 18:
                self.responses += f"\x1b[8;{self.rows};{self.cols}t".encode()
        # nieznane końcówki ignorujemy

    # ----------------------------------------------------------------- resize
    def _resize_height(self, buf: Buffer, new_rows: int, old_rows: int,
                       is_primary: bool) -> None:
        if new_rows < old_rows:
            shift = max(0, buf.cy - (new_rows - 1))
        else:
            shift = 0
        if shift:
            for _ in range(shift):
                row = buf.rows.pop(0)
                if is_primary:
                    self._push_history(row)
            buf.cy -= shift
        while len(buf.rows) > new_rows:
            buf.rows.pop()
        while len(buf.rows) < new_rows:
            buf.rows.append(Row(self.cols))
        buf.cy = max(0, min(new_rows - 1, buf.cy))
        buf.cx = max(0, min(self.cols - 1, buf.cx))
        buf.wrapnext = False
        buf.scroll_top = 0
        buf.scroll_bottom = new_rows - 1

    def resize(self, cols: int, rows: int) -> None:
        cols = max(2, int(cols))
        rows = max(1, int(rows))
        if cols == self.cols and rows == self.rows:
            return
        old_cols, old_rows = self.cols, self.rows
        self._last_row = None

        if cols == old_cols:
            self._resize_height(self.primary, rows, old_rows, True)
            self._resize_height(self.alt, rows, old_rows, False)
            self.rows = rows
            return

        # --- reflow szerokości ---
        # Puste wiersze poniżej kursora i ostatniej treści to tylko wypełnienie
        # ekranu — nie mogą wypychać treści do historii podczas zawijania.
        screen = self.primary.rows
        last_content = self.primary.cy
        for y in range(len(screen) - 1, self.primary.cy, -1):
            r = screen[y]
            blank = True
            for i in range(len(r.width)):
                if r.width[i] != 0 and not _is_blank_cell(r.text[i], r.width[i], r.attr[i]):
                    blank = False
                    break
            if not blank or r.wrapped:
                last_content = y
                break
        content_screen = screen[:last_content + 1]

        cursor_row = len(self.scrollback) + self.primary.cy
        combined = self.scrollback + content_screen
        new_all, cur = _reflow_rows(
            combined, old_cols, cols,
            cursor_row, max(0, min(old_cols - 1, self.primary.cx)))
        if cur is None:
            cur = (0, 0)

        new_scroll_count = max(0, len(new_all) - rows)
        new_scroll = new_all[:new_scroll_count]
        new_screen = new_all[new_scroll_count:]
        if len(new_screen) < rows:
            new_screen += [Row(cols) for _ in range(rows - len(new_screen))]

        if len(new_scroll) > self.max_scrollback + 128:
            trim = len(new_scroll) - self.max_scrollback
            new_scroll = new_scroll[trim:]
            self.history_trimmed += trim

        cy = max(0, min(rows - 1, cur[0] - new_scroll_count))
        cx = max(0, min(cols - 1, cur[1]))

        saved = self.primary.saved
        pb = Buffer.__new__(Buffer)
        pb.rows = new_screen
        pb.cx = cx
        pb.cy = cy
        pb.wrapnext = False
        pb.saved = saved
        pb.scroll_top = 0
        pb.scroll_bottom = rows - 1
        self.primary = pb
        self.scrollback = new_scroll

        ab = self.alt
        alt_new, alt_cur = _reflow_rows(
            ab.rows, old_cols, cols, ab.cy, max(0, min(old_cols - 1, ab.cx)))
        if alt_cur is None:
            alt_cur = (0, 0)
        if len(alt_new) > rows:
            if alt_cur[0] >= rows:
                shift = alt_cur[0] - rows + 1
                alt_new = alt_new[shift:]
                alt_cur = (alt_cur[0] - shift, alt_cur[1])
            alt_new = alt_new[:rows]
        while len(alt_new) < rows:
            alt_new.append(Row(cols))
        na = Buffer.__new__(Buffer)
        na.rows = alt_new
        na.cx = max(0, min(cols - 1, alt_cur[1]))
        na.cy = max(0, min(rows - 1, alt_cur[0]))
        na.wrapnext = False
        na.saved = ab.saved
        na.scroll_top = 0
        na.scroll_bottom = rows - 1
        self.alt = na

        self.cols = cols
        self.rows = rows
        self.tabs = sorted(t for t in self.tabs if t < cols)
        for t in range(DEFAULT_TAB, cols, DEFAULT_TAB):
            if t >= old_cols and t not in self.tabs:
                self.tabs.append(t)
        self.tabs.sort()
