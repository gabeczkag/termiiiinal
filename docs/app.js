/* Termiiiinal — interakcje strony (bez zależności zewnętrznych). */
(() => {
  "use strict";

  /* Palety 1:1 z termiiiinal/themes.py — podgląd terminala na stronie */
  const THEMES = {
    neon: {
      label: "Neon", desc: "granat · cyjan · fiolet",
      bg: "#070b14", fg: "#d8f3ff", cursor: "#57e6ff",
      selection_bg: "#1f4a68",
      palette: ["#1a2233", "#ff6b81", "#5ff5a0", "#ffd76e", "#63b3ff", "#c47bff", "#57e6ff", "#d8f3ff",
                "#3a4a66", "#ff8fa3", "#8affc1", "#ffe49a", "#8fcaff", "#d9a8ff", "#8ff0ff", "#ffffff"],
    },
    matrix: {
      label: "Matrix", desc: "czerń · neonowa zieleń",
      bg: "#030a04", fg: "#b6ffc5", cursor: "#4dff88",
      selection_bg: "#145c2b",
      palette: ["#06140a", "#ff6b6b", "#4dff88", "#d9ff70", "#4fb7ff", "#b388ff", "#63ffd0", "#b6ffc5",
                "#1f4a2c", "#ff8f8f", "#8cffb1", "#edffa8", "#8ed2ff", "#d3b8ff", "#a8ffe6", "#ffffff"],
    },
    sunset: {
      label: "Sunset", desc: "śliwka · róż · pomarańcz",
      bg: "#160a16", fg: "#ffe6ef", cursor: "#ffb07d",
      selection_bg: "#6b2f52",
      palette: ["#2a1428", "#ff6b86", "#8ff0b0", "#ffd67a", "#8aa7ff", "#ff7ac8", "#ffb07d", "#ffe6ef",
                "#5b3354", "#ff9ab0", "#b7ffcf", "#ffe6a6", "#b3c4ff", "#ffa8dc", "#ffd0a8", "#ffffff"],
    },
    ocean: {
      label: "Ocean", desc: "głębia · turkus · błękit",
      bg: "#04131c", fg: "#dbfaff", cursor: "#45d6d6",
      selection_bg: "#1a5a73",
      palette: ["#082230", "#ff7f8f", "#70edc0", "#ffe08a", "#5aa8ff", "#9b8cff", "#45d6d6", "#dbfaff",
                "#31586b", "#ffa3af", "#a3f7d7", "#fff0b8", "#8fc6ff", "#c0b6ff", "#8ff0f0", "#ffffff"],
    },
    retro: {
      label: "Retro", desc: "CRT · bursztyn",
      bg: "#0d0d0d", fg: "#ffdca3", cursor: "#ffc36b",
      selection_bg: "#5a4426",
      palette: ["#1b1712", "#ff7b7b", "#9be38a", "#ffe08a", "#8ab8e6", "#d6a3e6", "#7fd6c2", "#ffdca3",
                "#4a3f31", "#ffa0a0", "#c0f0b3", "#fff0b8", "#aed0f2", "#e8c2f2", "#a5e8d9", "#ffffff"],
    },
  };

  const STORAGE_KEY = "termiiiinal-theme";

  const hexToRgb = (hex) => {
    const v = hex.replace("#", "");
    return [parseInt(v.slice(0, 2), 16), parseInt(v.slice(2, 4), 16), parseInt(v.slice(4, 6), 16)];
  };
  const mix = (a, b, t) => {
    const A = hexToRgb(a), B = hexToRgb(b);
    return "#" + A.map((v, i) => Math.round(v + (B[i] - v) * t).toString(16).padStart(2, "0")).join("");
  };

  function applyTheme(name, persist = true) {
    const id = name in THEMES ? name : "neon";
    const t = THEMES[id];
    const vars = {
      "--t-bg": t.bg,
      "--t-fg": t.fg,
      "--t-muted": mix(t.bg, t.fg, 0.82),
      "--t-dim": mix(t.bg, t.fg, 0.68),
      "--t-accent": t.palette[6],
      "--t-accent2": t.palette[5],
      "--t-green": t.palette[2],
      "--t-yellow": t.palette[3],
      "--t-blue": t.palette[4],
      "--t-purple": t.palette[5],
      "--t-cursor": t.cursor,
      "--t-selection-bg": t.selection_bg,
    };
    document.querySelectorAll(".preview-terminal").forEach((el) => {
      el.dataset.theme = id;
      for (const [key, value] of Object.entries(vars)) el.style.setProperty(key, value);
    });

    document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
      const active = btn.dataset.themeChoice === id;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    const setText = (sel, text) => { const el = document.querySelector(sel); if (el) el.textContent = text; };
    setText("#mock-theme-name", t.label);
    setText("#mock-theme-desc", t.desc);
    setText("#mock-theme-cli", id);
    setText("#mock-theme-cli2", t.label);
    setText("#mock-theme-oc", `termiiiinal-${id}`);

    if (persist) {
      try { localStorage.setItem(STORAGE_KEY, id); } catch (_) {}
    }
  }

  function initThemes() {
    let saved = null;
    try { saved = localStorage.getItem(STORAGE_KEY); } catch (_) {}
    applyTheme(saved && THEMES[saved] ? saved : "neon", false);
    document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
      btn.addEventListener("click", () => applyTheme(btn.dataset.themeChoice));
    });
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise((resolve, reject) => {
      try {
        const area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "");
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        const ok = document.execCommand("copy");
        document.body.removeChild(area);
        ok ? resolve() : reject(new Error("copy failed"));
      } catch (err) {
        reject(err);
      }
    });
  }

  function initCopyButtons() {
    document.querySelectorAll(".copy-btn").forEach((btn) => {
      const original = btn.textContent;
      btn.addEventListener("click", async () => {
        const target = document.querySelector(btn.dataset.copyTarget);
        if (!target) return;
        const text = (target.innerText || target.textContent || "").replace(/\u00a0/g, " ").trim();
        try {
          await copyText(text);
          btn.textContent = "Skopiowano!";
          btn.classList.add("copied");
        } catch (_) {
          btn.textContent = "Nie udało się";
        }
        window.setTimeout(() => {
          btn.textContent = original;
          btn.classList.remove("copied");
        }, 1600);
      });
    });
  }

  function getRepoInfo() {
    const host = location.hostname;
    const segs = location.pathname.split("/").filter(Boolean);
    if (host.endsWith(".github.io")) {
      const owner = host.split(".")[0];
      const first = segs[0] || "";
      const repo = first && !first.includes(".") ? first : host;
      return { owner, repo, url: `https://github.com/${owner}/${repo}` };
    }
    if (host === "github.com" && segs.length >= 2) {
      return { owner: segs[0], repo: segs[1], url: `https://github.com/${segs[0]}/${segs[1]}` };
    }
    return null;
  }

  function initRepoLinks() {
    const info = getRepoInfo();
    if (!info) return;
    document.querySelectorAll("[data-repo-link], .repo-link").forEach((a) => {
      a.href = info.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
    });
    document.querySelectorAll(".repo-clone").forEach((el) => {
      el.textContent = `${info.url}.git`;
    });
  }

  function initNav() {
    const toggle = document.getElementById("nav-toggle");
    const nav = document.getElementById("site-nav");
    if (!toggle || !nav) return;
    const close = () => {
      nav.classList.remove("open");
      toggle.setAttribute("aria-expanded", "false");
      toggle.setAttribute("aria-label", "Otwórz menu");
    };
    toggle.addEventListener("click", () => {
      const open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? "Zamknij menu" : "Otwórz menu");
    });
    nav.querySelectorAll("a").forEach((a) => a.addEventListener("click", close));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
    document.addEventListener("click", (e) => {
      if (!nav.contains(e.target) && !toggle.contains(e.target)) close();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initThemes();
    initCopyButtons();
    initRepoLinks();
    initNav();
  });
})();
