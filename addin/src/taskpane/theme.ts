// Light or dark styling for the pane. Excel's own theme wins when the host reports it; otherwise the
// operating system preference applies. The stylesheet keys its tokens off <html data-theme>.

export type Theme = "light" | "dark";

function relativeLuminance(hex: string): number | null {
  const match = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!match) return null;
  const channel = (offset: number) => {
    const c = parseInt(match[1].slice(offset, offset + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(0) + 0.7152 * channel(2) + 0.0722 * channel(4);
}

/** Office's task pane background colour, when the host exposes it (Office.context.officeTheme). */
function officeBackground(): string | undefined {
  try {
    if (typeof Office === "undefined") return undefined;
    return Office.context?.officeTheme?.bodyBackgroundColor || undefined;
  } catch {
    return undefined;
  }
}

export function detectTheme(): Theme {
  const background = officeBackground();
  const luminance = background ? relativeLuminance(background) : null;
  // Office's "Dark Gray" theme reports a mid grey (#444 or so); treat anything that dark as dark.
  if (luminance !== null) return luminance < 0.2 ? "dark" : "light";
  if (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches) return "dark";
  return "light";
}

export function applyTheme(root: HTMLElement = document.documentElement): Theme {
  const theme = detectTheme();
  root.setAttribute("data-theme", theme);
  return theme;
}

/** Re-applies the theme when the OS preference changes. Returns an unsubscribe function. */
export function watchColorScheme(root: HTMLElement = document.documentElement): () => void {
  if (typeof window === "undefined" || !window.matchMedia) return () => undefined;
  const query = window.matchMedia("(prefers-color-scheme: dark)");
  const handler = () => applyTheme(root);
  query.addEventListener?.("change", handler);
  return () => query.removeEventListener?.("change", handler);
}
