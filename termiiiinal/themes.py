"""Motywy kolorystyczne Termiiiinala (tylko paleta terminala)."""

THEME_ORDER = ["neon", "matrix", "sunset", "ocean", "retro"]

THEMES = {
    "neon": {
        "label": "Neon",
        "bg": "#070b14",
        "fg": "#d8f3ff",
        "cursor": "#57e6ff",
        "cursor_text": "#071019",
        "selection_bg": "#1f4a68",
        "selection_fg": "#ffffff",
        "palette": [
            "#1a2233", "#ff6b81", "#5ff5a0", "#ffd76e",
            "#63b3ff", "#c47bff", "#57e6ff", "#d8f3ff",
            "#3a4a66", "#ff8fa3", "#8affc1", "#ffe49a",
            "#8fcaff", "#d9a8ff", "#8ff0ff", "#ffffff",
        ],
    },
    "matrix": {
        "label": "Matrix",
        "bg": "#030a04",
        "fg": "#b6ffc5",
        "cursor": "#4dff88",
        "cursor_text": "#021208",
        "selection_bg": "#145c2b",
        "selection_fg": "#eaffef",
        "palette": [
            "#06140a", "#ff6b6b", "#4dff88", "#d9ff70",
            "#4fb7ff", "#b388ff", "#63ffd0", "#b6ffc5",
            "#1f4a2c", "#ff8f8f", "#8cffb1", "#edffa8",
            "#8ed2ff", "#d3b8ff", "#a8ffe6", "#ffffff",
        ],
    },
    "sunset": {
        "label": "Sunset",
        "bg": "#160a16",
        "fg": "#ffe6ef",
        "cursor": "#ffb07d",
        "cursor_text": "#2a1020",
        "selection_bg": "#6b2f52",
        "selection_fg": "#fff5fa",
        "palette": [
            "#2a1428", "#ff6b86", "#8ff0b0", "#ffd67a",
            "#8aa7ff", "#ff7ac8", "#ffb07d", "#ffe6ef",
            "#5b3354", "#ff9ab0", "#b7ffcf", "#ffe6a6",
            "#b3c4ff", "#ffa8dc", "#ffd0a8", "#ffffff",
        ],
    },
    "ocean": {
        "label": "Ocean",
        "bg": "#04131c",
        "fg": "#dbfaff",
        "cursor": "#45d6d6",
        "cursor_text": "#032029",
        "selection_bg": "#1a5a73",
        "selection_fg": "#f0fdff",
        "palette": [
            "#082230", "#ff7f8f", "#70edc0", "#ffe08a",
            "#5aa8ff", "#9b8cff", "#45d6d6", "#dbfaff",
            "#31586b", "#ffa3af", "#a3f7d7", "#fff0b8",
            "#8fc6ff", "#c0b6ff", "#8ff0f0", "#ffffff",
        ],
    },
    "retro": {
        "label": "Retro",
        "bg": "#0d0d0d",
        "fg": "#ffdca3",
        "cursor": "#ffc36b",
        "cursor_text": "#221607",
        "selection_bg": "#5a4426",
        "selection_fg": "#fff3dc",
        "palette": [
            "#1b1712", "#ff7b7b", "#9be38a", "#ffe08a",
            "#8ab8e6", "#d6a3e6", "#7fd6c2", "#ffdca3",
            "#4a3f31", "#ffa0a0", "#c0f0b3", "#fff0b8",
            "#aed0f2", "#e8c2f2", "#a5e8d9", "#ffffff",
        ],
    },
}


def hex_to_rgb(value: str) -> tuple:
    """'#rrggbb' -> (r, g, b) w zakresie 0..1."""
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def resolve_theme(name: str) -> dict:
    return THEMES.get(name, THEMES["neon"])
