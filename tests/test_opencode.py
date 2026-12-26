"""Testy integracji Termiiiinal ↔ OpenCode (motywy, plugin, cli.json, nakładka)."""
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from termiiiinal import config, opencode  # noqa: E402
from termiiiinal.themes import THEME_ORDER, resolve_theme  # noqa: E402


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class TestOpencodeThemes(unittest.TestCase):
    def test_every_termiiiinal_theme_generates_complete_opencode_theme(self):
        required_base = {"categorical", "text", "background", "border", "scrollbar",
                         "diff", "syntax", "markdown"}
        for name in THEME_ORDER:
            doc = opencode.opencode_theme_document(name)
            self.assertEqual(doc["$schema"], opencode.SCHEMA_URL)
            self.assertTrue(required_base <= set(doc["base"]))
            t = resolve_theme(name)
            self.assertEqual(doc["base"]["background"]["base"], t["bg"])
            self.assertEqual(doc["base"]["text"]["base"], t["fg"])
            self.assertEqual(doc["base"]["background"]["selection"], t["selection_bg"])
            # akcje, formularze, feedback, diff, syntax i markdown są kompletne
            for group in ("primary", "secondary", "destructive"):
                self.assertIn("base", doc["base"]["text"]["action"][group])
                self.assertIn("base", doc["base"]["background"]["action"][group])
            self.assertEqual(len(doc["base"]["syntax"]), 9)
            self.assertEqual(len(doc["base"]["markdown"]), 14)
            for key in ("added", "removed", "context", "hunkHeader"):
                self.assertIn(key, doc["base"]["diff"]["text"])
            hues = doc["dark"]["hue"]
            for sem in ("accent", "interactive", "neutral"):
                self.assertIn(sem, hues)
            for hue in ("gray", "red", "orange", "yellow", "green", "cyan", "blue", "purple"):
                self.assertEqual(set(hues[hue]), {"100", "200", "300", "400", "500",
                                                  "600", "700", "800", "900"})
                for step, value in hues[hue].items():
                    self.assertRegex(value, r"^#[0-9a-f]{6}$")
            json.dumps(doc)  # serializowalne

    def test_theme_colors_differ_per_theme(self):
        bgs = {opencode.opencode_theme_document(n)["base"]["background"]["base"]
               for n in THEME_ORDER}
        self.assertEqual(len(bgs), len(THEME_ORDER))

    def test_cli_print_theme(self):
        mod = opencode
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = mod.main(["ocean", "--print"])
        self.assertEqual(rc, 0)
        doc = json.loads(buf.getvalue())
        self.assertEqual(doc["base"]["background"]["base"],
                         resolve_theme("ocean")["bg"])


class TestOpencodeSync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="termiiiinal_oc_test_")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, True))
        self.xdg = os.path.join(self.tmp, "xdg")
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.xdg)
        os.makedirs(self.home)
        self.env = {"XDG_CONFIG_HOME": self.xdg, "HOME": self.home,
                    "PATH": os.environ.get("PATH", "")}
        self.patch = mock.patch.dict(os.environ, self.env, clear=False)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_resolve_theme_name(self):
        self.assertEqual(opencode.resolve_theme_name("matrix"), "matrix")
        self.assertEqual(opencode.resolve_theme_name(None, {"TERMIIIINAL_THEME": "retro"}),
                         "retro")
        self.assertEqual(opencode.resolve_theme_name(None, {}), "neon")
        config.save_config({"theme": "ocean"})
        # zapisana konfiguracja jest aktualna także po zmianie motywu w locie
        self.assertEqual(opencode.resolve_theme_name(None, {"TERMIIIINAL_THEME": "neon"}),
                         "ocean")

    def test_sync_creates_themes_plugin_and_cli(self):
        info = opencode.sync_opencode_integration("sunset")
        cfg_dir = os.path.join(self.xdg, "opencode")
        self.assertEqual(info["config_dir"], cfg_dir)
        self.assertEqual(info["opencode_theme"], "termiiiinal-sunset")
        self.assertEqual(info["theme"], "sunset")
        cli_path = os.path.join(cfg_dir, "cli.json")
        self.assertTrue(os.path.isfile(cli_path))
        cli = read_json(cli_path)
        self.assertEqual(cli["$schema"], opencode.CLI_SCHEMA_URL)
        self.assertEqual(cli["theme"], {"name": "termiiiinal-sunset", "mode": "dark"})
        for name in THEME_ORDER:
            path = os.path.join(cfg_dir, "themes", f"termiiiinal-{name}.json")
            self.assertTrue(os.path.isfile(path), path)
            doc = read_json(path)
            self.assertEqual(doc["base"]["background"]["base"],
                             resolve_theme(name)["bg"])
        plugin_dir = os.path.join(cfg_dir, "plugins", "termiiiinal-shell")
        for filename in ("index.ts", "tui.ts"):
            self.assertTrue(os.path.isfile(os.path.join(plugin_dir, filename)))
        tui = read_text(os.path.join(plugin_dir, "tui.ts"))
        self.assertIn("termiiiinal.shell", tui)
        self.assertIn("prompt.footer.status", tui)
        self.assertIn("home.footer.status", tui)
        self.assertIn("user@host", tui)
        self.assertIn("TERMIIIINAL_SHELL", tui)

    def test_sync_is_idempotent(self):
        opencode.sync_opencode_integration("neon")
        again = opencode.sync_opencode_integration("neon")
        self.assertEqual(again["changed"], [])

    def test_sync_switches_theme_and_preserves_user_settings(self):
        cfg_dir = os.path.join(self.xdg, "opencode")
        os.makedirs(cfg_dir)
        cli_path = os.path.join(cfg_dir, "cli.json")
        with open(cli_path, "w") as f:
            json.dump({
                "theme": {"name": "tokyonight", "mode": "system"},
                "mouse": False,
                "keybinds": {"leader": "ctrl+x"},
            }, f)
        info = opencode.sync_opencode_integration("matrix")
        cli = read_json(cli_path)
        self.assertEqual(cli["theme"]["name"], "termiiiinal-matrix")
        self.assertEqual(cli["theme"]["mode"], "dark")
        self.assertIs(cli["mouse"], False)
        self.assertEqual(cli["keybinds"], {"leader": "ctrl+x"})
        self.assertIn(cli_path, info["changed"])
        # kolejna zmiana motywu przełącza tylko motyw
        opencode.sync_opencode_integration("retro")
        cli = read_json(cli_path)
        self.assertEqual(cli["theme"]["name"], "termiiiinal-retro")
        self.assertIs(cli["mouse"], False)

    def test_sync_invalid_cli_json_does_not_destroy_file(self):
        cfg_dir = os.path.join(self.xdg, "opencode")
        os.makedirs(cfg_dir)
        cli_path = os.path.join(cfg_dir, "cli.json")
        with open(cli_path, "w") as f:
            f.write("{zepsuty")
        with self.assertRaises(ValueError):
            opencode.sync_opencode_integration("neon")
        self.assertEqual(read_text(cli_path), "{zepsuty")

    def test_find_real_opencode_skips_project_wrapper(self):
        fake_dir = os.path.join(self.tmp, "fakebin")
        os.makedirs(fake_dir)
        fake = os.path.join(fake_dir, "opencode")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\necho real\n")
        os.chmod(fake, stat.S_IRWXU)
        env = {"PATH": os.path.join(ROOT, "bin") + os.pathsep + fake_dir,
               "HOME": self.home}
        found = opencode.find_real_opencode(env=env)
        self.assertEqual(found, fake)

    def test_plugin_assets_present(self):
        self.assertTrue(os.path.isfile(os.path.join(opencode.ASSETS_DIR, "tui.ts")))
        self.assertTrue(os.path.isfile(os.path.join(opencode.ASSETS_DIR, "index.ts")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
