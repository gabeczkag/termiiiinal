"""Testy jednostkowe silnika VT Termiiiinala (bez GTK)."""
import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from termiiiinal.vt import (  # noqa: E402
    Terminal, BOLD, ITALIC, UNDERLINE, INVERSE, DOUBLE_UNDERLINE,
    DEFAULT_ATTR,
)


def lines(term):
    return [r.plain_text() for r in term.active.rows]


def cells(term, row=0):
    r = term.active.rows[row]
    return list(zip(r.text, r.width))


class TestPrinting(unittest.TestCase):
    def test_basic_text_and_cursor(self):
        t = Terminal(20, 5)
        t.feed("hello")
        self.assertEqual(t.active.rows[0].plain_text(False), "hello" + " " * 15)
        self.assertEqual((t.active.cx, t.active.cy), (5, 0))
        self.assertEqual(t.active.scrollback if hasattr(t.active, "scrollback") else t.scrollback, [])

    def test_newline_keeps_column_cr_returns(self):
        t = Terminal(20, 5)
        t.feed("ab\nc")
        self.assertEqual(lines(t)[0], "ab")
        self.assertEqual(lines(t)[1], "  c")
        t.feed("\r\nd")
        self.assertEqual(lines(t)[2], "d")

    def test_backspace_and_tab(self):
        t = Terminal(30, 3)
        t.feed("abc\bX")
        self.assertEqual(lines(t)[0], "abX")
        t2 = Terminal(30, 3)
        t2.feed("a\tb")
        self.assertEqual(lines(t2)[0], "a       b")
        # HTS + TBC
        t3 = Terminal(30, 3)
        t3.feed("\x1b[1;4H\x1bH\x1b[1;1Hx\ty")
        self.assertEqual(lines(t3)[0], "x  y")

    def test_pending_wrap_and_wrapped_flag(self):
        t = Terminal(10, 5)
        t.feed("0123456789")
        self.assertTrue(t.active.wrapnext)
        self.assertFalse(t.active.rows[0].wrapped)
        self.assertEqual(t.active.cx, 9)
        t.feed("X")
        self.assertTrue(t.active.rows[0].wrapped)
        self.assertEqual(lines(t)[0], "0123456789")
        self.assertEqual(lines(t)[1], "X")

    def test_autowrap_off(self):
        t = Terminal(5, 2)
        t.feed("\x1b[?7labcdefgh")
        self.assertEqual(lines(t)[0], "abcdh")
        self.assertFalse(t.active.rows[0].wrapped)

    def test_scroll_and_history(self):
        t = Terminal(10, 3)
        t.feed("a\r\nb\r\nc\r\nd\r\ne")
        self.assertEqual(len(t.scrollback), 2)
        self.assertEqual([r.plain_text() for r in t.scrollback], ["a", "b"])
        self.assertEqual(lines(t), ["c", "d", "e"])
        self.assertEqual(t.history_pushes, 2)

    def test_reverse_index_top(self):
        t = Terminal(10, 3)
        t.feed("\x1b[2;1Ha\x1b[1;1H\x1bMb")
        self.assertEqual(lines(t), ["b", "", "a"])

    def test_insert_mode(self):
        t = Terminal(10, 2)
        t.feed("abcd\x1b[1;2H\x1b[4hX")
        self.assertEqual(lines(t)[0], "aXbcd")

    def test_rep(self):
        t = Terminal(10, 2)
        t.feed("A\x1b[3b")
        self.assertEqual(lines(t)[0], "AAAA")


class TestFastPaths(unittest.TestCase):
    def test_ascii_run_wraps_and_scrolls(self):
        t = Terminal(5, 3)
        t.feed("abcdefghijk")
        self.assertEqual(lines(t), ["abcde", "fghij", "k"])
        self.assertEqual(len(t.scrollback), 0)
        self.assertTrue(t.active.rows[1].wrapped)
        t.feed("lmnopqrstuvwxyz")
        self.assertEqual(lines(t), ["pqrst", "uvwxy", "z"])
        # 11 + 16 = 27 znaków w szerokości 5 → 6 wierszy, 3 w scrollbacku
        self.assertEqual(len(t.scrollback), 3)
        self.assertEqual([r.plain_text() for r in t.scrollback],
                         ["abcde", "fghij", "klmno"])
        allrows = [r.plain_text() for r in t.scrollback] + lines(t)
        self.assertEqual("".join(allrows), "abcdefghijklmnopqrstuvwxyz")

    def test_ascii_run_overwrites_wide_char(self):
        t = Terminal(8, 2)
        t.feed("😀\rABCDEFGH")
        self.assertEqual(lines(t)[0], "ABCDEFGH")
        self.assertTrue(all(w == 1 for w in t.active.rows[0].width))

    def test_fast_sgr_truecolor_and_reset(self):
        t = Terminal(10, 1)
        t.feed("\x1b[1m\x1b[38;2;10;20;30mA\x1b[48;2;40;50;60mB\x1b[22mC\x1b[39;49mD\x1b[0mE")
        row = t.active.rows[0]
        self.assertEqual(row.attr[0], ((10, 20, 30), None, 1))
        self.assertEqual(row.attr[1], ((10, 20, 30), (40, 50, 60), 1))
        self.assertEqual(row.attr[2], ((10, 20, 30), (40, 50, 60), 0))
        self.assertEqual(row.attr[3], (None, None, 0))
        self.assertEqual(row.attr[4], DEFAULT_ATTR)

    def test_fast_cursor_position(self):
        t = Terminal(10, 5)
        t.feed("\x1b[3;4HX")
        self.assertEqual(t.active.cy, 2)
        self.assertEqual(t.active.cx, 4)
        self.assertEqual(cells(t, 2)[3], ("X", 1))
        t.feed("\x1b[2HY")
        self.assertEqual(t.active.cy, 1)
        self.assertEqual(t.active.cx, 1)
        t.feed("\x1b[;6HZ")
        self.assertEqual(t.active.cy, 0)
        self.assertEqual(t.active.cx, 6)
        self.assertEqual(cells(t, 0)[5], ("Z", 1))

    def test_fast_ascii_preserves_insert_mode_fallback(self):
        t = Terminal(10, 2)
        t.feed("abcd\x1b[1;2H\x1b[4hXY")
        self.assertEqual(lines(t)[0], "aXYbcd")
        t.feed("\x1b[4l")


class TestUnicode(unittest.TestCase):
    def test_wide_char_cells(self):
        t = Terminal(10, 2)
        t.feed("A😀B")
        self.assertEqual(cells(t)[0:4],
                         [("A", 1), ("😀", 2), ("", 0), ("B", 1)])
        self.assertEqual(t.active.cx, 4)

    def test_emoji_at_last_column_wraps(self):
        t = Terminal(5, 2)
        t.feed("abcde😀")
        self.assertEqual(lines(t)[0], "abcde")
        self.assertTrue(t.active.rows[0].wrapped)
        self.assertEqual(cells(t, 1)[0], ("😀", 2))
        self.assertEqual(cells(t, 1)[1], ("", 0))

    def test_vs16_widens(self):
        t = Terminal(10, 2)
        t.feed("\u2764\ufe0fX")
        self.assertEqual(cells(t)[0], ("❤️", 2))
        self.assertEqual(cells(t)[1], ("", 0))
        self.assertEqual(cells(t)[2], ("X", 1))
        self.assertEqual(t.active.cx, 3)

    def test_flag_pair(self):
        t = Terminal(10, 2)
        t.feed("\U0001F1F5\U0001F1F1!")
        self.assertEqual(cells(t)[0], ("🇵🇱", 2))
        self.assertEqual(cells(t)[1], ("", 0))
        self.assertEqual(cells(t)[2], ("!", 1))
        self.assertEqual(t.active.cx, 3)

    def test_zwj_family_is_one_cluster(self):
        t = Terminal(10, 2)
        fam = "👨\u200d👩\u200d👧\u200d👦"
        t.feed(fam + "!")
        self.assertEqual(cells(t)[0], (fam, 2))
        self.assertEqual(cells(t)[1], ("", 0))
        self.assertEqual(cells(t)[2], ("!", 1))
        self.assertEqual(t.active.cx, 3)

    def test_combining_mark(self):
        t = Terminal(10, 2)
        t.feed("e\u0301x")
        self.assertEqual(cells(t)[0], ("e\u0301", 1))
        self.assertEqual(cells(t)[1], ("x", 1))
        self.assertEqual(t.active.cx, 2)

    def test_overwrite_wide_char_clears_partner(self):
        t = Terminal(10, 2)
        t.feed("😀\rA")
        self.assertEqual(cells(t)[0], ("A", 1))
        self.assertEqual(cells(t)[1], (" ", 1))
        t.feed("\r\nB😀\r C")
        # nadpisanie leada szerokiego znaku czyści kontynuację
        row = t.active.rows[1]
        self.assertEqual((row.text[0], row.width[0]), (" ", 1))
        self.assertEqual((row.text[1], row.width[1]), ("C", 1))
        self.assertEqual((row.text[2], row.width[2]), (" ", 1))


class TestSGR(unittest.TestCase):
    def test_basic_colors(self):
        t = Terminal(20, 2)
        t.feed("\x1b[31mR\x1b[92mG\x1b[0mN")
        attrs = [t.active.rows[0].attr[i] for i in range(3)]
        self.assertEqual(attrs[0], (1, None, 0))
        self.assertEqual(attrs[1], (10, None, 0))
        self.assertEqual(attrs[2], DEFAULT_ATTR)

    def test_256_and_truecolor(self):
        t = Terminal(20, 2)
        t.feed("\x1b[38;5;200mA\x1b[48;2;1;2;3mB\x1b[38:2::4:5:6mC\x1b[0m")
        r = t.active.rows[0]
        self.assertEqual(r.attr[0][0], 200)
        self.assertEqual(r.attr[1][1], (1, 2, 3))
        self.assertEqual(r.attr[1][0], 200)
        self.assertEqual(r.attr[2][0], (4, 5, 6))

    def test_flags(self):
        t = Terminal(20, 2)
        t.feed("\x1b[1;3;4;7mA\x1b[21;22;23;27mB\x1b[0m")
        a0 = t.active.rows[0].attr[0]
        a1 = t.active.rows[0].attr[1]
        self.assertTrue(a0[2] & BOLD)
        self.assertTrue(a0[2] & ITALIC)
        self.assertTrue(a0[2] & UNDERLINE)
        self.assertTrue(a0[2] & INVERSE)
        self.assertTrue(a1[2] & DOUBLE_UNDERLINE)
        self.assertFalse(a1[2] & (BOLD | ITALIC | UNDERLINE | INVERSE))
        # SGR 24 zdejmuje też podwójne podkreślenie
        t.feed("\x1b[24mC")
        self.assertFalse(t.active.rows[0].attr[2][2] & (DOUBLE_UNDERLINE | UNDERLINE))

    def test_colon_underline(self):
        t = Terminal(10, 1)
        t.feed("\x1b[4:2mA\x1b[4:0mB")
        self.assertTrue(t.active.rows[0].attr[0][2] & DOUBLE_UNDERLINE)
        self.assertFalse(t.active.rows[0].attr[1][2] & (DOUBLE_UNDERLINE | UNDERLINE))


class TestEraseAndEdit(unittest.TestCase):
    def test_erase_line_modes(self):
        t = Terminal(10, 2)
        t.feed("abcdefghij\x1b[1;4H\x1b[K")
        self.assertEqual(lines(t)[0], "abc")
        t2 = Terminal(10, 2)
        t2.feed("abcdefghij\x1b[1;4H\x1b[1K")
        self.assertEqual(lines(t2)[0], "    efghij")
        t3 = Terminal(10, 2)
        t3.feed("abcdefghij\x1b[1;4H\x1b[2K")
        self.assertEqual(lines(t3)[0], "")

    def test_erase_display_modes(self):
        t = Terminal(5, 3)
        t.feed("aaaaa\r\nbbbbb\r\nccccc\x1b[2;3H\x1b[J")
        self.assertEqual(lines(t), ["aaaaa", "bb", ""])
        t2 = Terminal(5, 3)
        t2.feed("aaaaa\r\nbbbbb\r\nccccc\x1b[2;3H\x1b[1J")
        self.assertEqual(lines(t2), ["", "   bb", "ccccc"])
        t3 = Terminal(5, 3)
        t3.feed("aaaaa\r\nbbbbb\x1b[2J")
        self.assertEqual(lines(t3), ["", "", ""])
        self.assertEqual((t3.active.cx, t3.active.cy), (4, 1))

    def test_bce_background_erase(self):
        t = Terminal(5, 1)
        t.feed("\x1b[44mAB\x1b[K")
        r = t.active.rows[0]
        self.assertEqual((r.text[0], r.attr[0]), ("A", (None, 4, 0)))
        self.assertEqual(r.attr[4], (None, 4, 0))
        self.assertEqual(r.width[4], 1)

    def test_ich_dch_ech(self):
        t = Terminal(8, 2)
        t.feed("abcdef\x1b[1;2H\x1b[2@")
        self.assertEqual(lines(t)[0], "a  bcdef")
        t2 = Terminal(8, 2)
        t2.feed("abcdef\x1b[1;2H\x1b[2P")
        self.assertEqual(lines(t2)[0], "adef")
        t3 = Terminal(8, 2)
        t3.feed("abcdef\x1b[1;2H\x1b[2X")
        self.assertEqual(lines(t3)[0], "a  def")

    def test_insert_delete_lines(self):
        t = Terminal(5, 4)
        t.feed("l1\r\nl2\r\nl3\r\nl4\x1b[2;1H\x1b[L")
        self.assertEqual(lines(t), ["l1", "", "l2", "l3"])
        self.assertEqual(t.active.cx, 0)
        t2 = Terminal(5, 4)
        t2.feed("l1\r\nl2\r\nl3\r\nl4\x1b[2;1H\x1b[2M")
        self.assertEqual(lines(t2), ["l1", "l4", "", ""])

    def test_scroll_up_down(self):
        t = Terminal(5, 3)
        t.feed("a\r\nb\r\nc\x1b[2S")
        self.assertEqual(lines(t), ["c", "", ""])
        # przy pełnym regionie SU wypycha wiersze do historii
        self.assertEqual([r.plain_text() for r in t.scrollback], ["a", "b"])
        self.assertEqual(t.history_pushes, 2)
        t.feed("\x1b[1T")
        self.assertEqual(lines(t), ["", "c", ""])
        self.assertEqual(len(t.scrollback), 2)


class TestCursorAndModes(unittest.TestCase):
    def test_cursor_movement(self):
        t = Terminal(10, 5)
        t.feed("\x1b[2;3HX\x1b[1AX\x1b[2DX\x1b[5;5HY")
        self.assertEqual(lines(t)[1][2], "X")
        self.assertEqual(lines(t)[0][3], "X")
        self.assertEqual(lines(t)[0][2], "X")
        self.assertEqual(lines(t)[4], "    Y")
        self.assertEqual((t.active.cx, t.active.cy), (5, 4))
        t.feed("\x1b[3d\x1b[4GZ")
        self.assertEqual(lines(t)[2], "   Z")

    def test_save_restore_cursor(self):
        t = Terminal(10, 3)
        t.feed("\x1b[2;4H\x1b[31m\x1b7\x1b[1;1H\x1b[0m\x1b8X")
        self.assertEqual(t.active.rows[1].text[3], "X")
        self.assertEqual(t.active.rows[1].attr[3], (1, None, 0))
        self.assertEqual((t.active.cx, t.active.cy), (4, 1))

    def test_scroll_region_and_origin(self):
        t = Terminal(5, 5)
        t.feed("\x1b[1;1Htop\x1b[2;4r")
        self.assertEqual((t.active.scroll_top, t.active.scroll_bottom), (1, 3))
        self.assertEqual((t.active.cx, t.active.cy), (0, 0))
        t.feed("\x1b[4;1Hbot\nnext")
        # region 2..4 przewinął się, wiersz 1 nietknięty, historia pusta
        self.assertEqual([r.plain_text() for r in t.active.rows][0], "top")
        self.assertEqual(t.scrollback, [])
        t2 = Terminal(5, 5)
        t2.feed("\x1b[2;4r\x1b[?6h\x1b[1;1HA\x1b[3;1HB")
        # origin mode: wiersz 1 = scroll_top (1), wiersz 3 = 3
        self.assertEqual(t2.active.rows[1].text[0], "A")
        self.assertEqual(t2.active.rows[3].text[0], "B")
        self.assertEqual(t2.active.cy, 3)

    def test_alternate_screen_1049(self):
        t = Terminal(10, 3)
        t.feed("main\x1b[?1049h")
        self.assertTrue(t.alt_active)
        self.assertEqual(lines(t), ["", "", ""])
        self.assertEqual((t.active.cx, t.active.cy), (0, 0))
        t.feed("alt\x1b[?1049l")
        self.assertFalse(t.alt_active)
        self.assertEqual(lines(t)[0], "main")
        self.assertEqual((t.active.cx, t.active.cy), (4, 0))

    def test_da_dsr(self):
        t = Terminal(10, 3)
        t.feed("abc\x1b[6n\x1b[c")
        self.assertEqual(t.take_responses(), b"\x1b[1;4R\x1b[?62;22c")
        t.feed("\x1b[5n\x1b[>c")
        self.assertEqual(t.take_responses(), b"\x1b[0n\x1b[>0;10;1c")

    def test_modes_and_decrqm(self):
        t = Terminal(10, 3)
        t.feed("\x1b[?1h\x1b[?7l\x1b[?25l\x1b[?2004h\x1b[?1000h\x1b[?1006h\x1b[?1004h")
        self.assertTrue(t.app_cursor)
        self.assertFalse(t.autowrap)
        self.assertFalse(t.cursor_visible)
        self.assertTrue(t.bracketed_paste)
        self.assertEqual(t.mouse_mode, 1000)
        self.assertTrue(t.mouse_sgr)
        self.assertTrue(t.focus_events)
        t.feed("\x1b[?2004$p\x1b[?9999$p")
        self.assertEqual(t.take_responses(), b"\x1b[?2004;1$y\x1b[?9999;0$y")

    def test_cursor_style(self):
        t = Terminal(10, 2)
        t.feed("\x1b[4 q")
        self.assertEqual((t.cursor_shape, t.cursor_blink), (1, False))
        t.feed("\x1b[5 q")
        self.assertEqual((t.cursor_shape, t.cursor_blink), (2, True))

    def test_osc_title_and_52(self):
        t = Terminal(10, 2)
        titles = []
        copied = []
        t.on_title = titles.append
        t.on_osc52 = copied.append
        t.feed("\x1b]0;Mój tytuł\x07\x1b]2;Drugi\x1b\\")
        self.assertEqual(titles, ["Mój tytuł", "Drugi"])
        self.assertEqual(t.title, "Drugi")
        payload = base64.b64encode("schowek".encode()).decode()
        t.feed(f"\x1b]52;c;{payload}\x07")
        self.assertEqual(copied, ["schowek"])

    def test_dec_graphics(self):
        t = Terminal(10, 2)
        t.feed("\x1b(0qx\x1b(Bq")
        self.assertEqual(cells(t)[0], ("─", 1))
        self.assertEqual(cells(t)[1], ("│", 1))
        self.assertEqual(cells(t)[2], ("q", 1))

    def test_soft_reset(self):
        t = Terminal(10, 3)
        t.feed("\x1b[31m\x1b[?1h\x1b[?25l\x1b[!pX")
        self.assertEqual(t.cur_attr, DEFAULT_ATTR)
        self.assertFalse(t.app_cursor)
        self.assertTrue(t.cursor_visible)
        self.assertEqual(t.active.rows[0].attr[0], DEFAULT_ATTR)


class TestReflow(unittest.TestCase):
    def test_grow_width_rejoins_wrapped_rows(self):
        t = Terminal(10, 24)
        t.feed("0123456789abcdefghij")
        self.assertEqual(lines(t)[0], "0123456789")
        self.assertEqual(lines(t)[1], "abcdefghij")
        self.assertEqual((t.active.cx, t.active.cy), (9, 1))
        t.resize(20, 24)
        self.assertEqual(lines(t)[0], "0123456789abcdefghij")
        self.assertEqual(lines(t)[1], "")
        self.assertEqual((t.active.cx, t.active.cy), (19, 0))
        self.assertFalse(t.active.rows[0].wrapped)

    def test_shrink_width_rewraps(self):
        t = Terminal(20, 24)
        t.feed("0123456789abcdefghij")
        t.resize(5, 24)
        self.assertEqual(lines(t)[0:4], ["01234", "56789", "abcde", "fghij"])
        self.assertTrue(t.active.rows[0].wrapped)
        self.assertTrue(t.active.rows[2].wrapped)
        self.assertFalse(t.active.rows[3].wrapped)
        self.assertEqual((t.active.cx, t.active.cy), (4, 3))

    def test_reflow_with_scrollback(self):
        t = Terminal(20, 3)
        t.feed("line1\r\nline2\r\nabcdefghij0123456789\r\nxxx")
        # ekran ma 3 wiersze: "line1" w historii, "line2" + zawinięta linia + "xxx" na ekranie
        self.assertEqual([r.plain_text() for r in t.scrollback], ["line1"])
        t.resize(10, 3)
        self.assertTrue(any(r.plain_text().startswith("abcdefghij") for r in t.scrollback + t.primary.rows))
        combined = [r.plain_text() for r in t.scrollback + t.primary.rows]
        self.assertIn("abcdefghij", combined)
        self.assertIn("0123456789", combined)
        self.assertEqual(t.primary.rows[-1].plain_text(), "xxx")

    def test_reflow_keeps_cursor_on_logical_line(self):
        t = Terminal(10, 24)
        t.feed("abcdefghijKLMNO")
        # zawinięte: wiersz 0 abcdefghij, wiersz 1 KLMNO; kursor w kol. 5 wiersza 1
        self.assertEqual((t.active.cx, t.active.cy), (5, 1))
        t.resize(10, 24)
        t.resize(20, 24)
        self.assertEqual(lines(t)[0], "abcdefghijKLMNO")
        self.assertEqual((t.active.cx, t.active.cy), (15, 0))

    def test_height_shrink_pushes_to_history(self):
        t = Terminal(10, 5)
        t.feed("l0\r\nl1\r\nl2\r\nl3\r\nl4")
        self.assertEqual((t.active.cx, t.active.cy), (2, 4))
        t.resize(10, 3)
        self.assertEqual([r.plain_text() for r in t.scrollback], ["l0", "l1"])
        self.assertEqual(lines(t), ["l2", "l3", "l4"])
        self.assertEqual(t.active.cy, 2)

    def test_height_grow_adds_blank_rows(self):
        t = Terminal(10, 2)
        t.feed("abc")
        t.resize(10, 4)
        self.assertEqual(lines(t), ["abc", "", "", ""])
        self.assertEqual(t.active.cy, 0)

    def test_resize_alt_screen(self):
        t = Terminal(10, 4)
        t.feed("\x1b[?1049h0123456789ABCDEF")
        t.resize(20, 4)
        self.assertEqual(t.alt.rows[0].plain_text(), "0123456789ABCDEF")
        self.assertEqual(t.alt.rows[1].plain_text(), "")
        t.feed("\x1b[?1049l")
        self.assertEqual(t.active.rows[0].plain_text(), "")

    def test_wide_char_reflow(self):
        t = Terminal(6, 10)
        t.feed("A😀B")
        t.resize(4, 10)
        # A(1) + 😀(2) = 3, B nie mieści się? kol. 3 + 1 = 4 > 4? mieści się dokładnie
        self.assertEqual(t.active.rows[0].plain_text(), "A😀B")
        t.resize(3, 10)
        # A(1)+😀(2)=3 w pierwszym, B w drugim
        self.assertEqual(t.active.rows[0].plain_text(), "A😀")
        self.assertEqual(t.active.rows[1].plain_text(), "B")



class TestTerminalQueries(unittest.TestCase):
    def test_osc_color_queries(self):
        t = Terminal(10, 2)
        t.set_theme_colors((216, 243, 255), (7, 11, 20), (87, 230, 255))
        t.feed("\x1b]10;?\x07\x1b]11;?\x1b\\\x1b]12;?\x07")
        resp = t.take_responses()
        self.assertEqual(
            resp,
            b"\x1b]10;rgb:d8d8/f3f3/ffff\x1b\\"
            b"\x1b]11;rgb:0707/0b0b/1414\x1b\\"
            b"\x1b]12;rgb:5757/e6e6/ffff\x1b\\",
        )

    def test_xtversion_query(self):
        t = Terminal(10, 2)
        t.feed("\x1b[>0q")
        resp = t.take_responses()
        self.assertTrue(resp.startswith(b"\x1bP>|Termiiiinal("))
        self.assertTrue(resp.endswith(b")\x1b\\"))

    def test_kitty_keyboard_query(self):
        t = Terminal(10, 2)
        t.feed("\x1b[?u")
        self.assertEqual(t.take_responses(), b"\x1b[?0u")

    def test_xtgettcap_unsupported(self):
        t = Terminal(10, 2)
        # DCS + q "indn" ST  (zapytanie fisha o terminfo)
        t.feed("\x1bP+q696e646e\x1b\\")
        self.assertEqual(t.take_responses(), b"\x1bP0+r696e646e\x1b\\")
        # treść DCS nie może wyciec na ekran
        t.feed("\x1bP+q7175657279\x07X")
        self.assertEqual(t.take_responses(), b"\x1bP0+r7175657279\x1b\\")
        self.assertEqual(cells(t)[0], ("X", 1))

    def test_tree_request_osc_7788(self):
        t = Terminal(20, 5)
        got = []
        t.on_tree_request = got.append
        t.feed("\x1b]7788;eyJyb290IjoiL3RtcCJ9\x07")
        self.assertEqual(got, ["eyJyb290IjoiL3RtcCJ9"])
        t.feed("\x1b]7777;cos\x07")  # nieznane OSC ignorowane
        self.assertEqual(got, ["eyJyb290IjoiL3RtcCJ9"])

    def test_theme_and_config_osc_requests(self):
        t = Terminal(20, 5)
        themes, picks, cfgs = [], [], []
        t.on_theme_set = themes.append
        t.on_theme_picker = lambda: picks.append(True)
        t.on_config_request = lambda: cfgs.append(True)
        t.feed("\x1b]7790;matrix\x07\x1b]7791;\x07\x1b]7792;\x07")
        self.assertEqual(themes, ["matrix"])
        self.assertEqual(picks, [True])
        self.assertEqual(cfgs, [True])

    def test_fish_boot_sequence_gets_answers(self):
        t = Terminal(80, 24)
        t.set_theme_colors((255, 255, 255), (0, 0, 0), (255, 0, 0))
        t.feed("\x1b[?u\x1b[>0q\x1b]11;?\x1b\\\x1b[?1049h\x1b[?1049l\x1b[0c")
        resp = t.take_responses()
        self.assertIn(b"\x1b[?0u", resp)
        self.assertIn(b"\x1b]11;rgb:0000/0000/0000\x1b\\", resp)
        self.assertTrue(resp.endswith(b"\x1b[?62;22c"))

    def test_osc4_palette_query(self):
        t = Terminal(10, 2)
        t.set_theme_palette([(255, 0, 0), (0, 255, 0)] + [(0, 0, 0)] * 14)
        t.feed("\x1b]4;0;?\x1b\\\x1b]4;1;?;5;?\x07")
        resp = t.take_responses()
        self.assertIn(b"\x1b]4;0;rgb:ffff/0000/0000\x1b\\", resp)
        self.assertIn(b"\x1b]4;1;rgb:0000/ffff/0000\x1b\\", resp)
        # indeksy spoza palety motywu liczone jak w xterm
        self.assertEqual(t.palette_rgb(196), (255, 0, 0))
        self.assertEqual(t.palette_rgb(232), (8, 8, 8))
        self.assertEqual(t.palette_rgb(255), (238, 238, 238))

    def test_pixel_size_queries(self):
        t = Terminal(80, 24)
        t.pixel_width, t.pixel_height = 800, 480
        t.cell_pixel_width, t.cell_pixel_height = 10, 20
        t.feed("\x1b[14t\x1b[16t")
        self.assertEqual(t.take_responses(), b"\x1b[4;480;800t\x1b[6;20;10t")

    def test_modify_other_keys_and_grapheme_mode(self):
        t = Terminal(10, 2)
        self.assertEqual(t._mode_state(2027, True), 2)
        t.feed("\x1b[?2027h")
        self.assertTrue(t.grapheme_clustering)
        self.assertEqual(t._mode_state(2027, True), 1)
        t.feed("\x1b[?2027l")
        self.assertEqual(t._mode_state(2027, True), 2)
        t.feed("\x1b[>4;1m")
        self.assertEqual(t.modify_other_keys, 1)
        t.feed("\x1b[>4;2m")
        self.assertEqual(t.modify_other_keys, 2)
        t.feed("\x1b[>4;0m")
        self.assertEqual(t.modify_other_keys, 0)
        # reset RIS zeruje tryb
        t.feed("\x1b[>4;1m\x1bc")
        self.assertEqual(t.modify_other_keys, 0)
        self.assertFalse(t.grapheme_clustering)

    def test_alt_screen_exit_clears_sync_output(self):
        t = Terminal(10, 2)
        t.feed("\x1b[?1049h\x1b[?2026hA")
        self.assertTrue(t.alt_active and t.sync_output)
        t.feed("\x1b[?1049l")
        self.assertFalse(t.alt_active)
        self.assertFalse(t.sync_output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
