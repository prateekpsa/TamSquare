// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { applyTheme, detectTheme } from "../../src/taskpane/theme";

function stubMatchMedia(dark: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({ matches: dark && query.includes("dark"), addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.documentElement.removeAttribute("data-theme");
});

describe("theme", () => {
  it("follows Excel's theme when the host reports its background colour", () => {
    stubMatchMedia(false);
    vi.stubGlobal("Office", { context: { officeTheme: { bodyBackgroundColor: "#262626" } } });
    expect(detectTheme()).toBe("dark");
    vi.stubGlobal("Office", { context: { officeTheme: { bodyBackgroundColor: "#FFFFFF" } } });
    expect(detectTheme()).toBe("light");
  });

  it("prefers Excel's theme over the operating system's", () => {
    stubMatchMedia(true);
    vi.stubGlobal("Office", { context: { officeTheme: { bodyBackgroundColor: "#ffffff" } } });
    expect(detectTheme()).toBe("light");
  });

  it("falls back to the operating system preference when Office has no theme", () => {
    stubMatchMedia(true);
    vi.stubGlobal("Office", { context: {} });
    expect(detectTheme()).toBe("dark");
    stubMatchMedia(false);
    expect(detectTheme()).toBe("light");
  });

  it("sets data-theme on the root element", () => {
    stubMatchMedia(true);
    expect(applyTheme()).toBe("dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });
});
