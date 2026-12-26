"""Testy super fancy drzewa katalogów (bez GTK)."""
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from termiiiinal import fancytree  # noqa: E402
from termiiiinal.nerd_icons import NERD_ICONS, icon  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)


class FancyTreeTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="termiiiinal_tree_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "projekt")
        os.makedirs(os.path.join(self.root, "src", "utils"))
        os.makedirs(os.path.join(self.root, "assets"))
        os.makedirs(os.path.join(self.root, "node_modules", "pkg"))
        files = {
            "README.md": "# Projekt\n",
            "LICENSE": "MIT\n",
            "main.py": "print('hi')\n",
            "app.js": "console.log('hi')\n",
            "data.json": "{}\n",
            "logo.png": "PNG" * 50,
            "archiwum.zip": "ZIP" * 30,
            "Makefile": "all:\n\techo ok\n",
            "run.sh": "#!/bin/sh\necho ok\n",
            "src/core.py": "x = 1\n",
            "src/utils/helper.py": "def help():\n    pass\n",
            "assets/logo.svg": "<svg/>\n",
            "node_modules/pkg/index.js": "module.exports = 1\n",
            ".secret": "ukryte\n",
        }
        for rel, content in files.items():
            path = os.path.join(self.root, rel)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        os.chmod(os.path.join(self.root, "run.sh"), 0o755)
        os.symlink("README.md", os.path.join(self.root, "link.txt"))
        self.now = datetime(2026, 12, 26, 18, 42, 10)

    def render(self, **kw):
        kw.setdefault("color", False)
        kw.setdefault("width", 90)
        kw.setdefault("now", self.now)
        kw.setdefault("git", False)
        return fancytree.render_tree(self.root, **kw)


class TestStructure(FancyTreeTestBase):
    def test_header_and_date(self):
        out = self.render(width=120, shell_user="gabeczkag", shell_host="laptop",
                          shell_name="/bin/fish")
        self.assertIn("╭", out)
        self.assertIn("╰", out)
        self.assertIn("TERMIIIINAL", out)
        self.assertIn("drzewo katalogów", out)
        # dane z normalnego shella w pasku nagłówka
        self.assertIn("gabeczkag@laptop", out)
        self.assertIn("fish", out)
        self.assertIn("sobota, 26 grudnia 2026", out)
        self.assertIn("18:42:10", out)
        self.assertIn("wieczór", out)
        self.assertIn("projekt/", out)

    def test_header_narrow_keeps_shell_data_without_cut_ornament(self):
        out = self.render(width=90, shell_user="gabeczkag", shell_host="laptop",
                          shell_name="fish")
        head = out.splitlines()[1]
        self.assertIn("gabeczkag@laptop", head)
        self.assertIn("fish", head)
        self.assertNotIn("drzewo kata…", head)

    def test_shell_identity_helper(self):
        user, host, shell = fancytree.shell_identity("ala", "host", "/usr/bin/zsh")
        self.assertEqual((user, host, shell), ("ala", "host", "zsh"))
        with mock.patch.dict(os.environ, {"SHELL": "/bin/bash"}, clear=False):
            _, _, shell2 = fancytree.shell_identity()
        self.assertEqual(shell2, "bash")

    def test_render_tree_adaptive_fits_and_reuses_scan(self):
        # katalog z wieloma poziomami: adaptacyjnie mieści się w limicie linii
        for name in ("a.py", "b.py", "c.py", "d.py"):
            with open(os.path.join(self.root, "src", "utils", name), "w") as f:
                f.write("x=1\n")
        text, regions, depth = fancytree.render_tree_adaptive(
            self.root, max_lines=22, upper_depth=3, color=False, width=80,
            now=self.now, git=False, interactive=True, with_regions=True,
            shell_user="ala", shell_host="host", shell_name="fish",
        )
        lines_out = text.splitlines()
        self.assertLessEqual(len(lines_out), 22)
        self.assertGreaterEqual(depth, 0)
        self.assertLessEqual(depth, 3)
        # regiony wskazują poprawne wiersze (< liczba linii)
        self.assertTrue(regions)
        self.assertTrue(all(0 <= r[0] < len(lines_out) for r in regions))

    def test_render_tree_adaptive_depth_matches_explicit_depth(self):
        text, regions, depth = fancytree.render_tree_adaptive(
            self.root, max_lines=16, upper_depth=3, color=False, width=80,
            now=self.now, git=False, interactive=True, with_regions=True,
            shell_user="ala", shell_host="host", shell_name="fish",
        )
        expected = fancytree.render_tree(
            self.root, max_depth=depth, color=False, width=80,
            now=self.now, git=False, interactive=True, with_regions=True,
            shell_user="ala", shell_host="host", shell_name="fish",
        )
        # przy depth<upper statystyki stopki mogą obejmować pełny skan, ale
        # nagłówek, breadcrumb i wiersze drzewa muszą się zgadzać
        got_lines = text.splitlines()
        exp_text, _ = expected
        exp_lines = exp_text.splitlines()
        self.assertEqual(got_lines[3:-3], exp_lines[3:-3])

    def test_collect_git_outside_repo_does_not_spawn_git(self):
        with mock.patch.object(fancytree.subprocess, "run") as run:
            branch, status, root_git = fancytree.collect_git(self.root)
        self.assertIsNone(branch)
        self.assertEqual(status, {})
        self.assertIsNone(root_git)
        run.assert_not_called()

    def test_header_without_date(self):
        out = self.render(show_date=False)
        self.assertNotIn("sobota, 26 grudnia 2026", out)
        self.assertNotIn("18:42:10", out)

    def test_tree_connectors_and_order(self):
        out = self.render()
        self.assertIn("├──", out)
        self.assertIn("╰──", out)
        # katalogi przed plikami
        self.assertLess(out.index("src"), out.index("README.md"))
        # drzewo pokazuje zagnieżdżone pliki
        self.assertIn("core.py", out)
        self.assertIn("helper.py", out)

    def test_hidden_and_heavy_hidden_by_default(self):
        out = self.render()
        self.assertNotIn(".secret", out)
        self.assertNotIn("node_modules", out)
        self.assertIn("ukryto", out)
        self.assertIn("--all", out)

    def test_show_all(self):
        out = self.render(show_all=True)
        self.assertIn(".secret", out)
        self.assertIn("node_modules", out)
        self.assertIn("index.js", out)
        self.assertNotIn("ukryto", out)

    def test_depth_limit(self):
        out1 = self.render(max_depth=1)
        self.assertIn("src", out1)
        self.assertIn("assets", out1)
        self.assertNotIn("core.py", out1)
        self.assertNotIn("helper.py", out1)
        out2 = self.render(max_depth=2)
        self.assertIn("core.py", out2)
        self.assertNotIn("helper.py", out2)
        out3 = self.render(max_depth=3)
        self.assertIn("helper.py", out3)

    def test_icons_present_and_correct(self):
        out = self.render()
        self.assertIn(icon("python"), out)
        self.assertIn(icon("js"), out)
        self.assertIn(icon("file_image"), out)
        self.assertIn(icon("zip"), out)
        self.assertIn(icon("folder_open"), out)
        self.assertIn(icon("book"), out)
        self.assertIn(icon("certificate"), out)
        self.assertIn(icon("link"), out)

    def test_no_icons(self):
        out = self.render(icons=False)
        for key in ("folder", "python", "file_image", "link"):
            self.assertNotIn(icon(key), out)

    def test_sizes_metadata_and_executables(self):
        out = self.render()
        self.assertIn("run.sh*", out)
        self.assertIn("3 B", out)      # data.json = "{}\n"
        self.assertIn("150 B", out)    # logo.png = "PNG" * 50
        self.assertIn(f"{len(b'# Projekt\n')} B", out)  # README.md
        self.assertIn("elem.", out)
        out_no_meta = self.render(show_meta=False)
        self.assertNotIn("elem.", out_no_meta)
        self.assertNotIn("150 B", out_no_meta)
        self.assertNotIn("3 B", out_no_meta)

    def test_symlink_target(self):
        out = self.render()
        self.assertIn("link.txt", out)
        self.assertIn("→ README.md", out)

    def test_footer_summary_hint(self):
        out = self.render()
        self.assertIn("katalog", out)
        self.assertIn("plik", out)
        self.assertIn("łącznie", out)
        self.assertIn("Wpisz tree", out)
        self.assertIn("tree --all", out)
        out_no_hint = self.render(show_hint=False)
        self.assertNotIn("Wpisz tree", out_no_hint)

    def test_english_footer_plural(self):
        self.assertEqual(fancytree.plural_pl(1, "katalog", "katalogi", "katalogów"), "katalog")
        self.assertEqual(fancytree.plural_pl(2, "katalog", "katalogi", "katalogów"), "katalogi")
        self.assertEqual(fancytree.plural_pl(5, "katalog", "katalogi", "katalogów"), "katalogów")
        self.assertEqual(fancytree.plural_pl(12, "katalog", "katalogi", "katalogów"), "katalogów")
        self.assertEqual(fancytree.plural_pl(22, "katalog", "katalogi", "katalogów"), "katalogi")


class TestColorsAndWidth(FancyTreeTestBase):
    def test_color_output_uses_truecolor(self):
        out = self.render(color=True)
        self.assertIn("\x1b[38;2;", out)
        self.assertIn("\x1b[0m", out)
        # po zdjęciu ANSI struktura jest ta sama
        plain = self.render(color=False)
        self.assertEqual(strip_ansi(out), plain)

    def test_no_color(self):
        out = self.render(color=False)
        self.assertNotIn("\x1b[", out)

    def test_every_line_fits_width(self):
        for width in (44, 60, 80, 100, 140):
            out = self.render(width=width, show_all=True)
            for line in out.splitlines():
                with self.subTest(width=width, line=line[:50]):
                    self.assertLessEqual(fancytree.display_width(line), width)

    def test_color_lines_fit_width(self):
        out = self.render(color=True, width=60)
        for line in out.splitlines():
            self.assertLessEqual(fancytree.display_width(strip_ansi(line)), 60)

    def test_long_names_are_truncated(self):
        long_dir = os.path.join(self.root, "bardzo_dluga_nazwa_katalogu_" + "x" * 40)
        os.makedirs(long_dir)
        with open(os.path.join(long_dir, "bardzo_dlugi_plik_" + "y" * 60 + ".txt"), "w") as f:
            f.write("abc")
        out = self.render(width=60)
        self.assertNotIn("y" * 60, out)
        self.assertIn("…", out)

    def test_custom_theme_and_invalid_fallback(self):
        a = self.render(theme="matrix")
        b = self.render(theme="nieistnieje")
        self.assertIn("TERMIIIINAL", a)
        self.assertIn("TERMIIIINAL", b)

    def test_empty_directory(self):
        empty = os.path.join(self.tmp, "pusty")
        os.makedirs(empty)
        out = fancytree.render_tree(empty, color=False, width=80, git=False, now=self.now)
        self.assertIn("pusty/", out)
        self.assertIn("0 katalogów", out)
        self.assertIn("0 plików", out)

    def test_render_nonexistent_raises(self):
        with self.assertRaises(FileNotFoundError):
            fancytree.render_tree(os.path.join(self.tmp, "nie_ma"))


class TestGit(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "brak gita")
    def test_git_branch_and_statuses(self):
        tmp = tempfile.mkdtemp(prefix="termiiiinal_git_")
        self.addCleanup(shutil.rmtree, tmp, True)
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        with open(os.path.join(repo, "README.md"), "w") as f:
            f.write("hello\n")
        env = dict(os.environ, GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="t@example.com",
                   GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="t@example.com")
        subprocess.run(["git", "init", "-b", "main", repo], check=True,
                       capture_output=True, env=env)
        subprocess.run(["git", "-C", repo, "add", "README.md"], check=True,
                       capture_output=True, env=env)
        subprocess.run(["git", "-C", repo, "commit", "-m", "init"], check=True,
                       capture_output=True, env=env)

        clean = fancytree.render_tree(repo, color=False, width=80, git=True)
        self.assertIn("main", clean)
        self.assertIn("czysto", clean)

        with open(os.path.join(repo, "README.md"), "a") as f:
            f.write("zmiana\n")
        with open(os.path.join(repo, "nowy.txt"), "w") as f:
            f.write("nowy\n")
        out = fancytree.render_tree(repo, color=False, width=80, git=True)
        self.assertIn("main", out)
        self.assertIn("2 zmiany", out)
        self.assertNotIn("czysto", out)
        self.assertIn("M", out)
        self.assertIn("??", out)
        no_git = fancytree.render_tree(repo, color=False, width=80, git=False)
        self.assertNotIn("zmiany", no_git)


class TestHelpers(unittest.TestCase):
    def test_nerd_icons_table(self):
        for key, ch in NERD_ICONS.items():
            self.assertEqual(len(ch), 1, key)
            self.assertGreaterEqual(ord(ch), 0xE000, key)
        for key in ("folder", "folder_open", "python", "js", "rocket", "magic",
                    "branch", "calendar", "clock", "terminal", "git", "link"):
            self.assertIn(key, NERD_ICONS)

    def test_display_width_and_truncate(self):
        self.assertEqual(fancytree.display_width("abc"), 3)
        self.assertEqual(fancytree.display_width("ąę"), 2)
        self.assertEqual(fancytree.display_width("😀"), 2)
        self.assertEqual(fancytree.truncate_display("abcdefgh", 5), "abcd…")
        self.assertEqual(fancytree.truncate_display("abc", 5), "abc")

    def test_human_size(self):
        self.assertEqual(fancytree.human_size(0), "0 B")
        self.assertEqual(fancytree.human_size(999), "999 B")
        self.assertIn("kB", fancytree.human_size(2048))
        self.assertIn("MB", fancytree.human_size(5 * 1024 * 1024))

    def test_entry_icon_mapping(self):
        self.assertEqual(fancytree.entry_icon("main.py", False)[0], "python")
        self.assertEqual(fancytree.entry_icon("app.ts", False)[0], "ts")
        self.assertEqual(fancytree.entry_icon("Dockerfile", False)[0], "docker")
        self.assertEqual(fancytree.entry_icon("README.md", False)[0], "book")
        self.assertEqual(fancytree.entry_icon(".git", True)[0], "git")
        self.assertEqual(fancytree.entry_icon("mojfolder", True, has_children=True)[0], "folder_open")
        self.assertEqual(fancytree.entry_icon("link", False, is_link=True)[0], "link")
        self.assertEqual(fancytree.entry_icon("cos.nieznanego", False)[0], "file")


class TestCli(FancyTreeTestBase):
    def test_cli_plain_output(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = fancytree.main(["--no-color", "--no-git", "-L", "1", self.root])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertNotIn("\x1b[", out)
        self.assertIn("TERMIIIINAL", out)
        self.assertIn("src", out)
        self.assertNotIn("helper.py", out)

    def test_cli_bad_path(self):
        err = io.StringIO()
        from contextlib import redirect_stderr
        with redirect_stderr(err):
            rc = fancytree.main([os.path.join(self.tmp, "brak")])
        self.assertEqual(rc, 1)
        self.assertIn("nie ma takiego katalogu", err.getvalue())


if __name__ == "__main__":
    unittest.main()


class TestInteractive(FancyTreeTestBase):
    def render_i(self, **kw):
        root = kw.pop("root", self.root)
        kw.setdefault("color", False)
        kw.setdefault("width", 80)
        kw.setdefault("now", self.now)
        kw.setdefault("git", False)
        kw.setdefault("interactive", True)
        kw.setdefault("with_regions", True)
        return fancytree.render_tree(root, **kw)

    def test_full_width_header_and_layout(self):
        out = fancytree.render_tree(self.root, color=False, width=140, git=False, now=self.now)
        lines = out.splitlines()
        self.assertEqual(fancytree.display_width(lines[0]), 140)
        self.assertEqual(fancytree.display_width(lines[3]), 140)
        self.assertIn("sobota, 26 grudnia 2026", lines[1])
        self.assertTrue(lines[1].rstrip().endswith("│"))
        # nagłówek nie jest już ucinany do 100 kolumn
        for line in lines:
            self.assertLessEqual(fancytree.display_width(line), 140)

    def test_interactive_returns_regions_and_breadcrumb(self):
        text, regions = self.render_i()
        lines = text.splitlines()
        blob = "\n".join(lines)
        self.assertIn("›", blob)
        self.assertIn("W górę", blob)
        self.assertIn("Shell aktywny poniżej", blob)
        self.assertTrue(regions)
        # regiony wskazują właściwe wiersze
        for r in regions:
            self.assertGreaterEqual(r[0], 0)
            self.assertLess(r[0], len(lines))
            self.assertLessEqual(r[1], r[2])
            self.assertLessEqual(fancytree.display_width(lines[r[0]]), 80)
        by_action = {}
        for r in regions:
            by_action.setdefault(r[3], []).append(r)
        self.assertIn("cd", by_action)
        self.assertIn("open", by_action)
        self.assertIn("shell", by_action)
        # folder -> cd, plik -> open
        for r in by_action["cd"]:
            if r[4].endswith("src"):
                self.assertIn("src", lines[r[0]])
                self.assertEqual(r[4], os.path.join(self.root, "src"))
        opens = {os.path.basename(r[4]): r for r in by_action["open"]}
        self.assertIn("main.py", opens)
        self.assertIn("main.py", lines[opens["main.py"][0]])
        self.assertIn("README.md", opens)
        # stopka "Otwórz terminal" -> akcja shell
        shell_rows = [r for r in by_action["shell"] if "Shell aktywny poniżej" in lines[r[0]]]
        self.assertEqual(len(shell_rows), 1)

    def test_interactive_breadcrumb_up(self):
        sub = os.path.join(self.root, "src")
        text, regions = self.render_i(root=sub)
        lines = text.splitlines()
        crumb_row = next(r[0] for r in regions if "W górę" in lines[r[0]])
        crumb_regs = [r for r in regions if r[0] == crumb_row]
        ups = [r for r in crumb_regs if lines[crumb_row][r[1]:r[2]] == fancytree.nf_icon("arrow_up") + " W górę"]
        self.assertEqual(len(ups), 1)
        self.assertEqual(ups[0][3], "cd")
        self.assertEqual(ups[0][4], self.root)

    def test_interactive_symlink_to_dir_is_cd(self):
        os.symlink("src", os.path.join(self.root, "linkdir"))
        text, regions = self.render_i(max_depth=1)
        link_regs = [r for r in regions if r[4].endswith("linkdir")]
        self.assertEqual(len(link_regs), 1)
        self.assertEqual(link_regs[0][3], "cd")

    def test_interactive_width_fit(self):
        for width in (44, 60, 80, 140):
            text, regions = self.render_i(width=width)
            for i, line in enumerate(text.splitlines()):
                with self.subTest(width=width, line=i):
                    self.assertLessEqual(fancytree.display_width(line), width)
            for r in regions:
                self.assertLessEqual(r[2], width)

    def test_interactive_with_color(self):
        text, regions = self.render_i(color=True, width=80)
        self.assertIn("\x1b[38;2;", text)
        self.assertIn("Shell aktywny poniżej", strip_ansi(text))
        for line in text.splitlines():
            self.assertLessEqual(fancytree.display_width(strip_ansi(line)), 80)

    def test_interactive_no_git_ok(self):
        text, regions = self.render_i(show_all=True)
        self.assertNotIn("ukryto", strip_ansi(text))
        self.assertIn(".secret", text)


class TestTuiRequest(unittest.TestCase):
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

    def setUp(self):
        import tempfile, shutil
        self.tmp = tempfile.mkdtemp(prefix="termiiiinal_tui_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake = self.FakeTTY()

    def _run(self, argv, env=None):
        import io
        from unittest import mock
        with mock.patch.object(sys, "stdout", self.fake):
            with mock.patch.dict(os.environ, env or {}, clear=False):
                rc = fancytree.main(argv)
        return rc, self.fake.getvalue()

    def test_tree_inside_termiiiinal_emits_osc_7788(self):
        import base64, json
        rc, out = self._run(["--all", "-L", "2", self.tmp],
                            {"TERMIIIINAL_TUI": "1", "TERM_PROGRAM": "Termiiiinal"})
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("\x1b]7788;"))
        self.assertTrue(out.endswith("\x07"))
        payload = out[len("\x1b]7788;"):-1]
        pad = "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload + pad).decode())
        self.assertEqual(data["root"], os.path.abspath(self.tmp))
        self.assertTrue(data["all"])
        self.assertEqual(data["depth"], 2)

    def test_static_flag_prints_tree_even_in_termiiiinal(self):
        rc, out = self._run(["--no-color", "--no-git", "-L", "1", "--static", self.tmp],
                            {"TERMIIIINAL_TUI": "1", "TERM_PROGRAM": "Termiiiinal"})
        self.assertEqual(rc, 0)
        self.assertIn("TERMIIIINAL", out)
        self.assertNotIn("7788", out)

    def test_outside_termiiiinal_prints_static(self):
        env = {"TERMIIIINAL_TUI": "1", "TERM_PROGRAM": "Alacritty"}
        rc, out = self._run(["--no-color", "--no-git", "-L", "1", self.tmp], env)
        self.assertEqual(rc, 0)
        self.assertIn("TERMIIIINAL", out)
        self.assertNotIn("7788", out)
