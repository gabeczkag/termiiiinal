"""Termiiiinal — ekrany konfiguracji i wyboru motywu (rysowane w terminalu)."""
from __future__ import annotations

import os
from datetime import datetime

from . import fancytree as ft
from .nerd_icons import icon as nf_icon
from .themes import THEME_ORDER, THEMES

THEME_DESC = {
    "neon": "granat · cyjan · fiolet",
    "matrix": "czerń · neonowa zieleń",
    "sunset": "śliwka · róż · pomarańcz",
    "ocean": "głębia · turkus · błękit",
    "retro": "CRT · bursztyn",
}

FIELD_LABELS = {
    "theme": "Motyw",
    "font_size": "Czcionka",
    "layout": "Układ",
    "shell": "Powłoka",
}
FIELDS = ["theme", "font_size", "layout", "shell"]
LAYOUT_LABELS = {"split": "Drzewo + shell", "plain": "Tylko terminal"}
LAYOUT_ORDER = ["split", "plain"]
FONT_SIZES = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 20.0]
SHELL_CANDIDATES = ["/bin/fish", "/usr/bin/fish", "/bin/bash", "/usr/bin/bash",
                    "/bin/zsh", "/usr/bin/zsh", "/bin/sh"]


def available_shells(current: str | None = None) -> list[str]:
    found = []
    seen_names = set()
    for path in SHELL_CANDIDATES:
        if not os.path.exists(path):
            continue
        name = os.path.basename(path)
        if name in seen_names:
            continue
        seen_names.add(name)
        found.append(path)
    if current and os.path.exists(current):
        name = os.path.basename(current)
        if name not in seen_names:
            found.append(current)
    if not found:
        found = ["/bin/sh"]
    return found


def cycle_value(field: str, value, step: int, shells: list[str]):
    if field == "theme":
        names = list(THEME_ORDER)
        idx = names.index(value) if value in names else 0
        return names[(idx + step) % len(names)]
    if field == "font_size":
        vals = sorted(set(FONT_SIZES + [float(value)]))
        idx = vals.index(float(value)) if float(value) in vals else min(
            range(len(vals)), key=lambda i: abs(vals[i] - float(value)))
        idx = max(0, min(len(vals) - 1, idx + step))
        return float(vals[idx])
    if field == "layout":
        idx = LAYOUT_ORDER.index(value) if value in LAYOUT_ORDER else 0
        return LAYOUT_ORDER[(idx + step) % len(LAYOUT_ORDER)]
    if field == "shell":
        if not shells:
            shells = ["/bin/sh"]
        idx = shells.index(value) if value in shells else 0
        return shells[(idx + step) % len(shells)]
    return value


def _rgb255(c):
    return tuple(max(0, min(255, int(round(v * 255)))) for v in c)


def _pill(text: str, fg_rgb, bg_rgb, selected: bool) -> str:
    """Przycisk: wybrany = wypełniony kolorem akcentu, inny = sam tekst."""
    fr, fg, fb = _rgb255(fg_rgb)
    br, bg, bb = _rgb255(bg_rgb)
    if selected:
        return (f"\x1b[1m\x1b[38;2;{br};{bg};{bb}m"
                f"\x1b[48;2;{fr};{fg};{fb}m{text}\x1b[0m")
    return f"\x1b[1m\x1b[38;2;{fr};{fg};{fb}m{text}\x1b[0m"


def _header(cols: int, pal: ft.Palette, title: str, subtitle: str,
            now: datetime) -> list[str]:
    inner = cols - 4
    side_rgb = ft._mix(pal.accent, pal.accent2, 0.5)
    l1 = [
        ft._seg(nf_icon("rocket") + " ", pal.accent, True),
        ft._seg("TERMIIIINAL", pal.accent, True, pal.accent2),
        ft._seg("  ·  " + title, pal.muted),
    ]
    r1 = [
        ft._seg(nf_icon("calendar") + " ", pal.accent2),
        ft._seg(ft.pl_date(now), pal.fg),
    ]
    mood_icon, mood_txt = ft.mood_for(now)
    l2 = [
        ft._seg(nf_icon("gear") + " ", pal.accent),
        ft._seg(subtitle, pal.fg),
    ]
    r2 = [
        ft._seg(nf_icon("clock") + " ", pal.accent),
        ft._seg(now.strftime("%H:%M:%S"), pal.fg),
        ft._seg("  ·  ", pal.bg_mid),
        ft._seg(nf_icon(mood_icon) + " ", pal.accent2),
        ft._seg(mood_txt, pal.muted),
    ]
    lines = [ft._border_line(cols, "╭", "╮", pal.accent, pal.accent2, True)]
    lines.append(ft._box_line(l1, r1, inner, pal, True, side_rgb))
    lines.append(ft._box_line(l2, r2, inner, pal, True, side_rgb))
    lines.append(ft._border_line(cols, "╰", "╯", pal.accent2, pal.accent, True))
    return lines


def _finalize(lines: list[str], regions: list, rows: int):
    lines = lines[:max(1, rows)]
    regions = [r for r in regions if 0 <= r[0] < len(lines)]
    return "\n".join(lines) + "\n", regions


# ---------------------------------------------------------------------------
# Kreator konfiguracji (pierwsze uruchomienie / komenda `konfiguracja`)
# ---------------------------------------------------------------------------

def render_config_screen(cols: int, rows: int, theme_name: str, values: dict,
                         index: int, active_theme: str, first_run: bool = False,
                         shells: list[str] | None = None,
                         now: datetime | None = None):
    """Zwraca (tekst_ansi, regiony). Region = (wiersz, c0, c1, akcja, payload)."""
    now = now or datetime.now()
    shells = shells or available_shells(values.get("shell"))
    pal = ft.Palette(theme_name)
    active_pal = ft.Palette(active_theme)
    cols = max(20, cols)

    lines = _header(
        cols, pal, "konfiguracja",
        "Pierwsze uruchomienie — ustaw swoje preferencje" if first_run
        else "Ustawienia Termiiiinala (zapisywane w ~/.config/termiiiinal)",
        now,
    )
    regions = []
    lines.append("")
    intro = ("Cześć! Wybierz motyw, czcionkę, układ i powłokę. "
             "Możesz to zmienić później komendą konfiguracja.")
    intro_segs = ft._fit_segs([
        ft._seg(nf_icon("magic") + " ", active_pal.accent2, True),
        ft._seg(intro, active_pal.fg),
    ], max(10, cols - 2))
    lines.append("  " + ft._render_segs(intro_segs, True))
    lines.append("")

    region_by_field = {}
    for i, field in enumerate(FIELDS):
        selected = index == i
        value = values.get(field)
        indent = 4
        label_w = 12
        prefix = "  › " if selected else "    "
        label = FIELD_LABELS[field]
        left_col = indent + label_w + 2
        # wartości i swatche
        if field == "theme":
            tname = value if value in THEMES else "neon"
            tp = ft.Palette(tname)
            name = THEMES[tname]["label"]
            val_segs = [ft._seg(name, tp.accent, True), ft._seg("  ", None)]
            sw = [tp.accent, tp.accent2, tp.blue, tp.green]
            for c in sw:
                val_segs.append(ft._seg("█", c, False))
            val_plain = name + "  ████"
            desc = THEME_DESC.get(tname, "")
        elif field == "font_size":
            val_plain = f"{float(value):g} pt"
            val_segs = [ft._seg(val_plain, pal.green, True)]
            desc = "rozmiar czcionki terminala (punkt) — Ctrl+Shift+ +/-/0"
        elif field == "layout":
            val_plain = LAYOUT_LABELS.get(value, str(value))
            val_segs = [ft._seg(val_plain, pal.green, True)]
            desc = ("drzewo u góry + shell na dole" if value == "split"
                    else "tylko terminal pełnoekranowy")
        else:  # shell
            val_plain = str(value or "/bin/sh")
            val_segs = [ft._seg(val_plain, pal.green, True)]
            desc = ("powłoka w terminalu" if first_run
                    else "nowa powłoka zadziała po ponownym otwarciu okna")
        val_w = ft.display_width(val_plain)
        right_col = left_col + 2 + val_w + 1  # pozycja strzałki › (za spacją)

        segs = [
            ft._seg(prefix, active_pal.accent if selected else None, selected),
            ft._seg(label.ljust(label_w), active_pal.fg, selected),
            ft._seg("  ", None),
            ft._seg("‹", active_pal.accent, selected),
            ft._seg(" ", None),
        ]
        segs.extend(val_segs)
        segs.append(ft._seg(" ", None))
        segs.append(ft._seg("›", active_pal.accent, selected))
        if desc and cols >= 74:
            segs.append(ft._seg("   —  " + desc, active_pal.muted))
        segs = ft._fit_segs(segs, cols)
        row_idx = len(lines)
        lines.append(ft._render_segs(segs, True))
        # regiony strzałek (jeśli mieszczą się w szerokości)
        if left_col < cols:
            regions.append((row_idx, left_col, left_col + 1, "cfg_prev", field))
        if right_col < cols:
            regions.append((row_idx, right_col, right_col + 1, "cfg_next", field))
        region_by_field[field] = row_idx

    # podpowiedź dla zaznaczonej pozycji
    lines.append("")
    if index < len(FIELDS):
        field = FIELDS[index]
        if field == "theme":
            tip = f"Motyw: {THEMES.get(values['theme'], THEMES['neon'])['label']} — podgląd zmienia się na żywo"
        elif field == "font_size":
            tip = "Rozmiar czcionki — zmiana zadziała po zapisaniu"
        elif field == "layout":
            tip = "Drzewo + shell: drzewo u góry, shell na dole · Tylko terminal: klasyczny pełny ekran"
        else:
            tip = "Wybierz powłokę (fish, bash, zsh, sh)"
    elif index == 4:
        tip = "Zapisz konfigurację i uruchom terminal"
    else:
        tip = "Anuluj bez zapisywania" if not first_run else "Użyj ustawień domyślnych i uruchom"
    tip_segs = ft._fit_segs([
        ft._seg(nf_icon("info") + " ", active_pal.accent, True),
        ft._seg(tip, active_pal.muted),
    ], max(10, cols - 2))
    lines.append("  " + ft._render_segs(tip_segs, True))
    lines.append("")

    # przyciski Zapisz / Anuluj (krótsze etykiety w wąskim oknie)
    if cols >= 72:
        save_label = "Zapisz i uruchom"
        cancel_label = "Anuluj" if not first_run else "Domyślne i uruchom"
    else:
        save_label = "Zapisz"
        cancel_label = "Anuluj" if not first_run else "Domyślne"
    save_txt = f"[ {save_label} ]"
    cancel_txt = f"[ {cancel_label} ]"
    btn_indent = 4
    cancel_col = btn_indent + ft.display_width(save_txt) + 3
    btn_segs = [
        ft._seg(" " * btn_indent, None),
        ft._seg(save_txt, active_pal.green if index == 4 else active_pal.muted,
                index == 4),
        ft._seg("   ", active_pal.muted),
        ft._seg(cancel_txt, active_pal.accent if index == 5 else active_pal.muted,
                index == 5),
    ]
    btn_segs = ft._fit_segs(btn_segs, cols)
    btn_row = len(lines)
    lines.append(ft._render_segs(btn_segs, True))
    if btn_indent < cols:
        regions.append((btn_row, btn_indent, min(cols, btn_indent + len(save_txt)),
                        "cfg_save", ""))
    if cancel_col < cols:
        regions.append((btn_row, cancel_col, min(cols, cancel_col + len(cancel_txt)),
                        "cfg_cancel", ""))
    lines.append("")
    hint = ft._fit_segs([
        ft._seg(nf_icon("terminal") + " ", active_pal.accent, True),
        ft._seg("↑↓ wybór  ·  ←→ zmiana  ·  Enter zatwierdź  ·  Esc anuluj  ·  mysz: klik w ‹ › lub przyciski",
                active_pal.muted),
    ], max(10, cols - 2))
    lines.append("  " + ft._render_segs(hint, True))
    return _finalize(lines, regions, rows)


# ---------------------------------------------------------------------------
# Wybór motywu (komenda `motywy`)
# ---------------------------------------------------------------------------

def render_theme_screen(cols: int, rows: int, preview_theme: str, index: int,
                        now: datetime | None = None):
    now = now or datetime.now()
    cols = max(20, cols)
    idx = max(0, min(len(THEME_ORDER) - 1, index))
    pal = ft.Palette(preview_theme)
    lines = _header(
        cols, pal, "motywy",
        "Wybierz motyw — podgląd i całe drzewo zmieniają się na żywo",
        now,
    )
    regions = []
    lines.append("")

    for i, name in enumerate(THEME_ORDER):
        t = THEMES[name]
        tp = ft.Palette(name)
        selected = i == idx
        prefix = "  › " if selected else "    "
        sw = [tp.accent, tp.accent2, tp.blue, tp.green, tp.yellow]
        segs = [
            ft._seg(prefix, pal.accent if selected else None, selected),
        ]
        for c in sw:
            segs.append(ft._seg("██", c, False))
        segs.append(ft._seg("  ", None))
        segs.append(ft._seg(t["label"].ljust(8), tp.accent, True))
        segs.append(ft._seg("  " + THEME_DESC.get(name, "").ljust(28), pal.muted))
        if cols >= 96:
            segs.extend([
                ft._seg("  ", None),
                ft._seg("Aa ", tp.fg, selected),
                ft._seg(nf_icon("python") + " ", tp.yellow),
                ft._seg("termiiiinal", tp.accent, selected),
                ft._seg(" " + nf_icon("folder_open") + " ", tp.muted),
                ft._seg("~/projekty", tp.green),
            ])
        segs = ft._fit_segs(segs, cols)
        row_idx = len(lines)
        lines.append(ft._render_segs(segs, True))
        regions.append((row_idx, 0, cols, "theme_select", name))
    lines.append("")

    # podgląd wybranego motywu (zawsze w jego własnych kolorach)
    tp = ft.Palette(THEME_ORDER[idx])
    preview = [
        ft._seg(nf_icon("magic") + " ", tp.accent2, True),
        ft._seg("Podgląd:  ", pal.muted),
        ft._seg(nf_icon("rocket") + " ", tp.accent, True),
        ft._seg("Termiiiinal", tp.accent, True, tp.accent2),
        ft._seg("  ·  ", tp.bg_mid),
        ft._seg(nf_icon("python") + " ", tp.yellow),
        ft._seg("main.py", tp.fg),
        ft._seg("  ·  ", tp.bg_mid),
        ft._seg(nf_icon("folder_open") + " ", tp.accent),
        ft._seg("projekty/", tp.fg, True),
        ft._seg("  ·  ", tp.bg_mid),
        ft._seg(nf_icon("check") + " ", tp.green),
        ft._seg("gotowe", tp.green, True),
        ft._seg("  ·  ", tp.bg_mid),
        ft._seg(nf_icon("bolt") + " ", tp.yellow, True),
        ft._seg("szybko", tp.yellow),
    ]
    preview = ft._fit_segs(preview, max(10, cols - 2))
    lines.append("  " + ft._render_segs(preview, True))
    lines.append("")

    # przyciski
    apply_txt = "[ Zastosuj ]"
    cancel_txt = "[ Anuluj ]"
    cancel_col = 4 + ft.display_width(apply_txt) + 3
    btn_segs = [
        ft._seg("    ", None),
        ft._seg(apply_txt, tp.green, True),
        ft._seg("   ", pal.muted),
        ft._seg(cancel_txt, pal.accent, True),
    ]
    btn_row = len(lines)
    lines.append(ft._render_segs(ft._fit_segs(btn_segs, cols), True))
    regions.append((btn_row, 4, min(cols, 4 + len(apply_txt)), "theme_apply", ""))
    regions.append((btn_row, cancel_col, min(cols, cancel_col + len(cancel_txt)),
                    "theme_cancel", ""))
    lines.append("")
    hint = ft._fit_segs([
        ft._seg(nf_icon("terminal") + " ", pal.accent, True),
        ft._seg("↑↓ wybór  ·  Enter zastosuj  ·  Esc anuluj  ·  klik w wiersz = wybierz, Zastosuj = zapisz",
                pal.muted),
    ], max(10, cols - 2))
    lines.append("  " + ft._render_segs(hint, True))
    return _finalize(lines, regions, rows)
