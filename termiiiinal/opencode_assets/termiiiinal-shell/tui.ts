/**
 * Termiiiinal ↔ OpenCode — pasek statusu w stylu Termiiiinala.
 *
 * Zastępuje `prompt.footer.status` paskiem z danymi z normalnego shella:
 *   user@host  ~/projekt  fish  ⎇ main  ◈ Provider  ✻ Model        ✦ tytuł sesji
 *
 * Kolory pochodzą z aktywnego motywu OpenCode (termiiiinal-*), który jest
 * synchronizowany z motywem Termiiiinala. Brak JSX — OpenCode ładuje ten plik
 * bez kompilacji przez transform Solid.
 */
import { Plugin } from "@opencode/plugin/tui"
import { createElement, insert, setProp } from "@opentui/solid"
import { createSignal } from "solid-js"
import { homedir, hostname, userInfo } from "node:os"

type Context = Plugin.Context
type Run = { text: string; color?: unknown; bold?: boolean }

const node = (tag: string, props: Record<string, unknown>, children: unknown[] = []) => {
  const element = createElement(tag as any)
  for (const [key, value] of Object.entries(props)) setProp(element as any, key, value)
  for (const child of children) insert(element as any, child as any)
  return element as any
}

const text = (runs: Run[], props: Record<string, unknown> = {}) =>
  node(
    "text",
    { wrapMode: "none", ...props },
    runs.map((run) => node("span", { style: { fg: run.color, bold: run.bold } }, [run.text])),
  )

const shellUser = (() => {
  try {
    return process.env.USER || process.env.LOGNAME || userInfo().username || "user"
  } catch {
    return process.env.USER || process.env.LOGNAME || "user"
  }
})()

const shellHost = (() => {
  try {
    return hostname().split(".")[0] || "localhost"
  } catch {
    return process.env.HOSTNAME?.split(".")[0] || "localhost"
  }
})()

const shellName = (() => {
  const shell = process.env.TERMIIIINAL_SHELL || process.env.SHELL || ""
  return shell.split("/").filter(Boolean).pop() || ""
})()

const home = (() => {
  try {
    return homedir()
  } catch {
    return process.env.HOME || ""
  }
})()

const truncateMiddle = (value: string, max: number): string => {
  if (value.length <= max) return value
  const head = Math.max(1, Math.floor((max - 3) / 2))
  const tail = Math.max(1, max - 3 - head)
  return `${value.slice(0, head)}…${value.slice(-tail)}`
}

const shortenPath = (directory: string, max = 40): string => {
  if (!directory) return ""
  const shown = home && (directory === home || directory.startsWith(home + "/"))
    ? `~${directory.slice(home.length)}`
    : directory
  return truncateMiddle(shown, max)
}

const pathRuns = (directory: string, base: unknown, muted: unknown, max = 40): Run[] => {
  const shown = shortenPath(directory, max)
  const cut = shown.lastIndexOf("/")
  if (cut <= 0) return [{ text: shown, color: base, bold: true }]
  return [
    { text: shown.slice(0, cut + 1), color: muted },
    { text: shown.slice(cut + 1), color: base, bold: true },
  ]
}

const humanCase = (id: string): string =>
  id
    .split(/[-_:\s]+/)
    .filter(Boolean)
    .map((word) => (/^gpt$|^ai$|^llm$|^vl$/.test(word) ? word.toUpperCase() : word.charAt(0).toUpperCase() + word.slice(1)))
    .join(" ")

const shortModel = (id: string): string => (id.split("/").pop() ?? id).replace(/-\d{8}$/, "")

const PROVIDER_NAMES: Record<string, string> = {
  "opencode-go": "OpenCode Go",
  "opencode": "OpenCode",
  "github-copilot": "GitHub Copilot",
  "openai": "OpenAI",
  "openrouter": "OpenRouter",
  "deepseek": "DeepSeek",
  "anthropic": "Anthropic",
  "google": "Google",
  "xai": "xAI",
  "lmstudio": "LM Studio",
}

const runWidth = (runs: Run[]): number => runs.reduce((sum, run) => sum + run.text.length, 0)

const joinRuns = (parts: (Run[] | undefined)[]): Run[] => {
  const present = parts.filter((part): part is Run[] => part !== undefined && part.length > 0)
  return present.flatMap((part, index) => (index === 0 ? part : [{ text: "  ·  ", color: undefined }, ...part]))
}

const leftParts = (context: Context, sessionID: string | undefined, room: number): Run[] => {
  const theme: any = context.theme
  const base = theme.text?.base
  const muted = theme.text?.muted
  const accent = theme.syntax?.keyword ?? base
  const green = theme.syntax?.string ?? accent
  const yellow = theme.syntax?.type ?? accent
  const blue = theme.syntax?.function ?? accent
  const session = sessionID ? context.data.session.get(sessionID) : undefined
  const location = context.location ?? context.data.location.default()
  const directory = session?.location?.directory ?? location?.directory ?? process.cwd()
  let branch: string | undefined
  try {
    branch = context.data.location.vcs.info(location)?.branch?.current
  } catch {
    branch = undefined
  }
  const model = context.ui.model.current()

  const parts: (Run[] | undefined)[] = [
    [{ text: `${shellUser}@${shellHost}`, color: accent, bold: true }],
    pathRuns(directory, base, muted, room > 80 ? 42 : room > 56 ? 28 : 16),
    shellName ? [{ text: shellName, color: green }] : undefined,
    branch ? [{ text: `⎇ ${truncateMiddle(branch, 28)}`, color: green, bold: true }] : undefined,
    model
      ? [{ text: `◈ ${PROVIDER_NAMES[model.providerID] ?? humanCase(model.providerID)}`, color: blue }]
      : undefined,
    model ? [{ text: `✻ ${humanCase(shortModel(model.modelID))}`, color: yellow }] : undefined,
  ]

  // W wąskim oknie najpierw znikają model, provider, gałąź i nazwa shella —
  // user@host i ścieżka zostają (jak w normalnym promptcie).
  const dropOrder = [5, 4, 3, 2]
  let result = joinRuns(parts)
  for (const index of dropOrder) {
    if (runWidth(result) <= room) break
    parts[index] = undefined
    result = joinRuns(parts)
  }
  return result
}

const statusline = (context: Context, sessionID: string | undefined, room: number) => {
  const theme: any = context.theme
  const left = leftParts(context, sessionID, room)
  let title = ""
  if (sessionID) {
    try {
      title = context.data.session.get(sessionID)?.title?.trim() ?? ""
    } catch {
      title = ""
    }
  }
  const gap = 2
  const roomForTitle = room - runWidth(left) - gap
  const showTitle = title.length > 0 && roomForTitle >= 11
  const shownTitle = showTitle ? truncateMiddle(title, Math.min(44, Math.max(8, roomForTitle - 2))) : ""

  return node(
    "box",
    {
      flexDirection: "row",
      flexGrow: 1,
      flexShrink: 1,
      minWidth: 0,
      gap,
      justifyContent: "space-between",
    },
    [
      text(left, { flexShrink: 1, minWidth: 0 }),
      showTitle
        ? text([{ text: `✦ ${shownTitle}`, color: theme.text?.base }], { flexShrink: 0 })
        : node("box", {}),
    ],
  )
}

export default Plugin.define({
  id: "termiiiinal.shell",
  setup(context) {
    try {
      void context.data.location.vcs.sync(context.location).catch(() => {})
      void context.data.location.model.sync(context.location).catch(() => {})
      void context.data.location.agent.sync(context.location).catch(() => {})
    } catch {}

    const releasePrompt = context.ui.slot({
      replace: "prompt.footer.status",
      render: (input: any) => {
        const [room, setRoom] = createSignal(0)
        // Tryb "shell" w composerze: zostaw czytelny status shella.
        if (input?.mode === "shell") {
          return text([{ text: `${shellUser}@${shellHost}  ·  shell`, color: context.theme.text.base }])
        }
        return node(
          "box",
          {
            flexDirection: "row",
            flexGrow: 1,
            flexShrink: 1,
            minWidth: 0,
            onSizeChange(this: { width: number }) {
              const measured = this.width
              queueMicrotask(() => setRoom(measured || 80))
            },
          },
          [
            () =>
              input?.sessionID && context.data.session.status(input.sessionID) === "running"
                ? text([{ text: "● ", color: context.theme.syntax?.keyword ?? context.theme.text.base }, { text: "working…", color: context.theme.text.muted }])
                : statusline(context, input?.sessionID, room() || 80),
          ],
        )
      },
    })

    const releaseHome = context.ui.slot({
      append: "home.footer.status",
      render: () =>
        text([
          { text: `${shellUser}@${shellHost}`, color: context.theme.syntax?.keyword ?? context.theme.text.base, bold: true },
          ...(shellName ? [{ text: ` · ${shellName}`, color: context.theme.syntax?.string ?? context.theme.text.muted }] : []),
        ]),
    })

    return () => {
      releasePrompt?.()
      releaseHome?.()
    }
  },
})
