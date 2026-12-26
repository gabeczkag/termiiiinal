/* Termiiiinal — interakcje strony (bez zależności zewnętrznych). */
(() => {
  "use strict";

  /* Palety 1:1 z termiiiinal/themes.py */
  const THEMES = {
    neon: {
      label: "Neon", desc: "granat · cyjan · fiolet",
      bg: "#070b14", fg: "#d8f3ff", cursor: "#57e6ff", cursor_text: "#071019",
      selection_bg: "#1f4a68", selection_fg: "#ffffff",
      palette: ["#1a2233", "#ff6b81", "#5ff5a0", "#ffd76e", "#63b3ff", "#c47bff", "#57e6ff", "#d8f3ff",
                "#3a4a66", "#ff8fa3", "#8affc1", "#ffe49a", "#8fcaff", "#d9a8ff", "#8ff0ff", "#ffffff"],
    },
    matrix: {
      label: "Matrix", desc: "czerń · neonowa zieleń",
      bg: "#030a04", fg: "#b6ffc5", cursor: "#4dff88", cursor_text: "#021208",
      selection_bg: "#145c2b", selection_fg: "#eaffef",
      palette: ["#06140a", "#ff6b6b", "#4dff88", "#d9ff70", "#4fb7ff", "#b388ff", "#63ffd0", "#b6ffc5",
                "#1f4a2c", "#ff8f8f", "#8cffb1", "#edffa8", "#8ed2ff", "#d3b8ff", "#a8ffe6", "#ffffff"],
    },
    sunset: {
      label: "Sunset", desc: "śliwka · róż · pomarańcz",
      bg: "#160a16", fg: "#ffe6ef", cursor: "#ffb07d", cursor_text: "#2a1020",
      selection_bg: "#6b2f52", selection_fg: "#fff5fa",
      palette: ["#2a1428", "#ff6b86", "#8ff0b0", "#ffd67a", "#8aa7ff", "#ff7ac8", "#ffb07d", "#ffe6ef",
                "#5b3354", "#ff9ab0", "#b7ffcf", "#ffe6a6", "#b3c4ff", "#ffa8dc", "#ffd0a8", "#ffffff"],
    },
    ocean: {
      label: "Ocean", desc: "głębia · turkus · błękit",
      bg: "#04131c", fg: "#dbfaff", cursor: "#45d6d6", cursor_text: "#032029",
      selection_bg: "#1a5a73", selection_fg: "#f0fdff",
      palette: ["#082230", "#ff7f8f", "#70edc0", "#ffe08a", "#5aa8ff", "#9b8cff", "#45d6d6", "#dbfaff",
                "#31586b", "#ffa3af", "#a3f7d7", "#fff0b8", "#8fc6ff", "#c0b6ff", "#8ff0f0", "#ffffff"],
    },
    retro: {
      label: "Retro", desc: "CRT · bursztyn",
      bg: "#0d0d0d", fg: "#ffdca3", cursor: "#ffc36b", cursor_text: "#221607",
      selection_bg: "#5a4426", selection_fg: "#fff3dc",
      palette: ["#1b1712", "#ff7b7b", "#9be38a", "#ffe08a", "#8ab8e6", "#d6a3e6", "#7fd6c2", "#ffdca3",
                "#4a3f31", "#ffa0a0", "#c0f0b3", "#fff0b8", "#aed0f2", "#e8c2f2", "#a5e8d9", "#ffffff"],
    },
  };

  const STORAGE_KEY = "termiiiinal-theme";
  const root = document.documentElement;

  const hexToRgb = (hex) => {
    const v = hex.replace("#", "");
    return [parseInt(v.slice(0, 2), 16), parseInt(v.slice(2, 4), 16), parseInt(v.slice(4, 6), 16)];
  };
  const mix = (a, b, t) => {
    const A = hexToRgb(a), B = hexToRgb(b);
    const c = A.map((v, i) => Math.round(v + (B[i] - v) * t));
    return "#" + c.map((v) => v.toString(16).padStart(2, "0")).join("");
  };
  const rgba = (hex, alpha) => {
    const [r, g, b] = hexToRgb(hex);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  };

  function applyTheme(name, persist = true) {
    const t = THEMES[name] || THEMES.neon;
    const vars = {
      "--bg": t.bg,
      "--fg": t.fg,
      "--selection-bg": t.selection_bg,
      "--selection-fg": t.selection_fg,
      "--cursor": t.cursor,
      "--accent": t.palette[6],
      "--accent2": t.palette[5],
      "--green": t.palette[2],
      "--yellow": t.palette[3],
      "--red": t.palette[1],
      "--blue": t.palette[4],
      "--muted": mix(t.fg, t.bg, 0.58),
      "--dim": mix(t.fg, t.bg, 0.40),
      "--surface": mix(t.bg, t.fg, 0.055),
      "--panel": mix(t.bg, t.fg, 0.095),
      "--panel-2": mix(t.bg, t.fg, 0.145),
      "--border": rgba(t.fg, 0.12),
      "--border-strong": rgba(t.fg, 0.24),
    };
    for (const [key, value] of Object.entries(vars)) root.style.setProperty(key, value);
    root.dataset.theme = name in THEMES ? name : "neon";

    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", t.bg);

    document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
      const active = btn.dataset.themeChoice === root.dataset.theme;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    const id = root.dataset.theme;
    const setText = (sel, text) => { const el = document.querySelector(sel); if (el) el.textContent = text; };
    setText("#mock-theme-name", t.label);
    setText("#mock-theme-desc", t.desc);
    setText("#mock-theme-cli", id);
    setText("#mock-theme-cli2", t.label);
    setText("#mock-theme-oc", `termiiiinal-${id}`);

    if (persist) {
      try { localStorage.setItem(STORAGE_KEY, root.dataset.theme); } catch (_) {}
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

  function initReveal() {
    const items = Array.from(document.querySelectorAll(".reveal"));
    if (!("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return; // treść jest domyślnie widoczna
    }
    const fold = window.innerHeight * 0.94;
    const below = items.filter((el) => el.getBoundingClientRect().top > fold);
    if (below.length === 0) return;
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("visible");
          observer.unobserve(entry.target);
        }
      }
    }, { threshold: 0.06, rootMargin: "0px 0px -36px 0px" });
    below.forEach((el) => {
      el.classList.add("will-reveal");
      observer.observe(el);
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initThemes();
    initCopyButtons();
    initRepoLinks();
    initNav();
    initReveal();
  });
})();
