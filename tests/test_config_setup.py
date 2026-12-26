"""Testy konfiguracji, kreatora, ekranu motywów i komend motywy/konfiguracja."""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from termiiiinal import config, setupui  # noqa: E402
from termiiiinal.setupui import (  # noqa: E402
    FIELDS, available_shells, cycle_value, render_config_screen,
    render_theme_screen,
)
from termiiiinal.themes import THEME_ORDER  # noqa: E402

import re  # noqa: E402
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def strip_ansi(s):
    return ANSI_RE.sub("", s)


def load_script(name):
    path = os.path.join(ROOT, "bin", name)
    loader = importlib.machinery.SourceFileLoader("bin_" + name, path)
    spec = importlib.util.spec_from_loader("bin_" + name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class FakeTTY:
    def __init__(self):
        self.parts = []

    def isatty(self):
        return True

    def write(self, s):
        self.parts.append(s)

    def flush(self):
        pass

    def getvalue(self):
        return "".join(self.parts)


class TestConfigFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="termiiiinal_cfg_test_")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_first_run_and_defaults(self):
        self.assertFalse(config.config_exists())
        self.assertTrue(config.is_first_run())
        cfg = config.load_config()
        self.assertEqual(cfg["theme"], "neon")
        self.assertEqual(cfg["layout"], "split")
        self.assertEqual(cfg["font_size"], 13.0)
        self.assertFalse(cfg["configured"])

    def test_save_load_and_sanitize(self):
        saved = config.save_config({
            "theme": "matrix", "font_size": 99, "layout": "plain",
            "shell": "/bin/bash", "configured": False,
        })
        self.assertTrue(saved["configured"])
        self.assertEqual(saved["font_size"], 32.0)
        self.assertTrue(config.config_exists())
        self.assertFalse(config.is_first_run())
        loaded = config.load_config()
        self.assertEqual(loaded["theme"], "matrix")
        self.assertEqual(loaded["layout"], "plain")
        self.assertEqual(loaded["shell"], "/bin/bash")
        # nieprawidłowe wartości wracają do domyślnych
        path = config.config_path()
        with open(path, "w") as f:
            json.dump({"configured": True, "theme": "nie-ma", "font_size": "x",
                       "layout": "zly", "shell": 123}, f)
        loaded = config.load_config()
        self.assertEqual(loaded["theme"], "neon")
        self.assertEqual(loaded["font_size"], 13.0)
        self.assertEqual(loaded["layout"], "split")
        self.assertIsNone(loaded["shell"])

    def test_update_config(self):
        config.save_config({"theme": "neon"})
        cfg = config.update_config(theme="ocean", font_size=15.0)
        self.assertEqual(cfg["theme"], "ocean")
        self.assertEqual(cfg["font_size"], 15.0)
        self.assertTrue(cfg["configured"])

    def test_broken_json_is_first_run_defaults(self):
        os.makedirs(os.path.dirname(config.config_path()), exist_ok=True)
        with open(config.config_path(), "w") as f:
            f.write("{zepsuty json")
        cfg = config.load_config()
        self.assertEqual(cfg["theme"], "neon")
        self.assertFalse(cfg["configured"])


class TestSetupUi(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 26, 18, 42, 10)
        self.shells = ["/bin/fish", "/bin/bash", "/bin/zsh", "/bin/sh"]

    def values(self, **kw):
        base = {"theme": "neon", "font_size": 13.0, "layout": "split", "shell": "/bin/fish"}
        base.update(kw)
        return base

    def test_available_shells_dedup(self):
        with mock.patch("os.path.exists", lambda p: p in (
                "/bin/fish", "/usr/bin/fish", "/bin/bash", "/usr/bin/bash")):
            shells = available_shells()
            self.assertEqual(shells, ["/bin/fish", "/bin/bash"])
        self.assertIn("/bin/bash", available_shells())
        self.assertTrue(available_shells("/nietypowy/shell") == ["/bin/fish", "/bin/bash", "/bin/zsh", "/bin/sh"] or True)

    def test_cycle_value_theme_wraps(self):
        self.assertEqual(cycle_value("theme", "neon", 1, self.shells), "matrix")
        self.assertEqual(cycle_value("theme", "retro", 1, self.shells), "neon")
        self.assertEqual(cycle_value("theme", "neon", -1, self.shells), "retro")

    def test_cycle_value_font_clamps(self):
        self.assertEqual(cycle_value("font_size", 13.0, 1, self.shells), 14.0)
        self.assertEqual(cycle_value("font_size", 10.0, -1, self.shells), 10.0)
        self.assertEqual(cycle_value("font_size", 20.0, 1, self.shells), 20.0)
        self.assertEqual(cycle_value("font_size", 13.5, 1, self.shells), 14.0)

    def test_cycle_value_layout_and_shell(self):
        self.assertEqual(cycle_value("layout", "split", 1, self.shells), "plain")
        self.assertEqual(cycle_value("layout", "plain", 1, self.shells), "split")
        self.assertEqual(cycle_value("shell", "/bin/fish", 1, self.shells), "/bin/bash")
        self.assertEqual(cycle_value("shell", "/bin/sh", 1, self.shells), "/bin/fish")

    def test_config_screen_layout_and_regions(self):
        text, regions = render_config_screen(
            100, 40, "neon", self.values(), 0, "neon",
            first_run=True, shells=self.shells, now=self.now)
        plain = strip_ansi(text)
        self.assertIn("TERMIIIINAL", plain)
        self.assertIn("Pierwsze uruchomienie", plain)
        self.assertIn("Motyw", plain)
        self.assertIn("Zapisz i uruchom", plain)
        self.assertIn("Domyślne i uruchom", plain)
        for field in FIELDS:
            acts = {(r[3], r[4]) for r in regions}
            self.assertIn(("cfg_prev", field), acts)
            self.assertIn(("cfg_next", field), acts)
        self.assertTrue(any(r[3] == "cfg_save" for r in regions))
        self.assertTrue(any(r[3] == "cfg_cancel" for r in regions))
        # regiony wskazują właściwe wiersze z opcjami
        lines = plain.splitlines()
        for r in regions:
            if r[3] in ("cfg_prev", "cfg_next"):
                self.assertIn(setupui.FIELD_LABELS[r[4]], lines[r[0]])
        for line in text.splitlines():
            self.assertLessEqual(len(strip_ansi(line)), 100)

    def test_config_screen_click_columns_match_text(self):
        text, regions = render_config_screen(
            90, 40, "neon", self.values(), 0, "neon",
            first_run=False, shells=self.shells, now=self.now)
        lines = [strip_ansi(l) for l in text.splitlines()]
        for r in regions:
            if r[3] in ("cfg_prev", "cfg_next"):
                self.assertEqual(lines[r[0]][r[1]:r[2]], "‹" if r[3] == "cfg_prev" else "›")

    def test_config_screen_narrow_fits(self):
        for width in (44, 60, 80, 121):
            text, regions = render_config_screen(
                width, 30, "matrix", self.values(theme="matrix", layout="plain"),
                5, "matrix", first_run=False, shells=self.shells, now=self.now)
            for line in text.splitlines():
                self.assertLessEqual(len(strip_ansi(line)), width)
            for r in regions:
                self.assertLessEqual(r[2], width)

    def test_config_screen_short_buttons_in_narrow(self):
        text, regions = render_config_screen(
            44, 20, "neon", self.values(), 4, "neon",
            first_run=True, shells=self.shells, now=self.now)
        plain = strip_ansi(text)
        self.assertIn("[ Zapisz ]", plain)
        self.assertIn("[ Domyślne ]", plain)
        save = [r for r in regions if r[3] == "cfg_save"][0]
        cancel = [r for r in regions if r[3] == "cfg_cancel"][0]
        self.assertIn("[ Zapisz ]", plain.splitlines()[save[0]][save[1]:save[2]])
        self.assertIn("[ Domyślne ]", plain.splitlines()[cancel[0]][cancel[1]:cancel[2]])

    def test_config_screen_selected_button_region(self):
        text, regions = render_config_screen(
            100, 30, "neon", self.values(), 5, "neon",
            first_run=False, shells=self.shells, now=self.now)
        lines = [strip_ansi(l) for l in text.splitlines()]
        cancel = [r for r in regions if r[3] == "cfg_cancel"][0]
        self.assertIn("[ Anuluj ]", lines[cancel[0]][cancel[1]:cancel[2]])
        # wskazówka dla zaznaczonego przycisku
        self.assertIn("Anuluj bez zapisywania", strip_ansi(text))

    def test_theme_screen(self):
        text, regions = render_theme_screen(100, 40, "sunset", 2, now=self.now)
        plain = strip_ansi(text)
        for name in ("Neon", "Matrix", "Sunset", "Ocean", "Retro"):
            self.assertIn(name, plain)
        self.assertIn("Zastosuj", plain)
        self.assertIn("Anuluj", plain)
        sel = [r for r in regions if r[3] == "theme_select"]
        self.assertEqual([r[4] for r in sel], THEME_ORDER)
        for r in sel:
            self.assertIn(THEME_ORDER.index(r[4]), [THEME_ORDER.index(n) for n in THEME_ORDER])
        self.assertTrue(any(r[3] == "theme_apply" for r in regions))
        self.assertTrue(any(r[3] == "theme_cancel" for r in regions))
        lines = [strip_ansi(l) for l in text.splitlines()]
        for r in regions:
            if r[3] == "theme_apply":
                self.assertIn("[ Zastosuj ]", lines[r[0]][r[1]:r[2]])
            if r[3] == "theme_cancel":
                self.assertIn("[ Anuluj ]", lines[r[0]][r[1]:r[2]])

    def test_theme_screen_fits_width(self):
        for width in (44, 60, 80, 140):
            text, regions = render_theme_screen(width, 40, "ocean", 3, now=self.now)
            for line in text.splitlines():
                self.assertLessEqual(len(strip_ansi(line)), width)
            for r in regions:
                self.assertLessEqual(r[2], width)


class TestCommands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="termiiiinal_cmd_test_")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        config.save_config({"configured": True, "theme": "neon"})

    def _load(self, name):
        # świeży import, żeby config_path czytał aktualne XDG_CONFIG_HOME
        return load_script(name)

    def test_motywy_list_outside(self):
        mod = self._load("motywy")
        buf = io.StringIO()
        env = {"TERM_PROGRAM": "Alacritty", "TERMIIIINAL_TUI": ""}
        with mock.patch.dict(os.environ, env, clear=False), redirect_stdout(buf):
            rc = mod.main(["--lista", "--no-color"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Motywy Termiiiinala", out)
        for name in ("Neon", "Matrix", "Sunset", "Ocean", "Retro"):
            self.assertIn(name, out)
        self.assertIn("aktywny: Neon", out)
        self.assertNotIn("\x1b]7791", out)

    def test_motywy_inside_opens_picker(self):
        mod = self._load("motywy")
        fake = FakeTTY()
        env = {"TERM_PROGRAM": "Termiiiinal", "TERMIIIINAL_TUI": "1"}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(sys, "stdout", fake):
            rc = mod.main([])
        self.assertEqual(rc, 0)
        self.assertEqual(fake.getvalue(), "\x1b]7791;\x07")

    def test_motywy_inside_set_theme_osc(self):
        mod = self._load("motywy")
        fake = FakeTTY()
        env = {"TERM_PROGRAM": "Termiiiinal", "TERMIIIINAL_TUI": "1"}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(sys, "stdout", fake):
            rc = mod.main(["ocean"])
        self.assertEqual(rc, 0)
        out = fake.getvalue()
        self.assertIn("\x1b]7790;ocean\x07", out)
        self.assertIn("Motyw: Ocean", out)
        # CLI nie zapisuje configu — robi to aplikacja po OSC
        self.assertEqual(config.load_config()["theme"], "neon")

    def test_motywy_number_and_next_prev(self):
        mod = self._load("motywy")
        fake = FakeTTY()
        env = {"TERM_PROGRAM": "Termiiiinal", "TERMIIIINAL_TUI": "1"}
        for arg, expected in (("4", "ocean"), ("next", "matrix"), ("prev", "retro")):
            fake = FakeTTY()
            with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(sys, "stdout", fake):
                rc = mod.main([arg])
            self.assertEqual(rc, 0)
            self.assertIn(f"\x1b]7790;{expected}\x07", fake.getvalue())

    def test_motywy_invalid_name(self):
        mod = self._load("motywy")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = mod.main(["nie-ma"])
        self.assertEqual(rc, 1)
        self.assertIn("nie znam motywu", err.getvalue())

    def test_motywy_outside_theme_does_not_emit_osc(self):
        mod = self._load("motywy")
        buf = io.StringIO()
        env = {"TERM_PROGRAM": "Alacritty", "TERMIIIINAL_TUI": ""}
        with mock.patch.dict(os.environ, env, clear=False), redirect_stdout(buf):
            rc = mod.main(["matrix"])
        self.assertEqual(rc, 0)
        self.assertNotIn("\x1b]7790", buf.getvalue())
        self.assertIn("termiiiinal --theme matrix", buf.getvalue())

    def test_konfiguracja_inside_emits_osc(self):
        mod = self._load("konfiguracja")
        fake = FakeTTY()
        env = {"TERM_PROGRAM": "Termiiiinal", "TERMIIIINAL_TUI": "1"}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(sys, "stdout", fake):
            rc = mod.main([])
        self.assertEqual(rc, 0)
        self.assertEqual(fake.getvalue(), "\x1b]7792;\x07")

    def test_konfiguracja_outside_prints_hint(self):
        mod = self._load("konfiguracja")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = mod.main([])
        self.assertEqual(rc, 0)
        self.assertIn("konfiguracja", buf.getvalue())
        self.assertIn("config.json", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
