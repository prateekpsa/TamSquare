// Thin wrappers over Office.js so the rest of the code (and the tests) do not touch globals directly.

/** Opens the task pane through the shared runtime (SharedRuntime 1.1). Never throws. */
export async function showTaskpane(): Promise<void> {
  try {
    if (typeof Office !== "undefined" && Office.addin?.showAsTaskpane) {
      await Office.addin.showAsTaskpane();
    }
  } catch {
    // The pane may already be open, or the host may not support it; the cell text says what to do.
  }
}

export function isSafeHttpUrl(url: string | null | undefined): url is string {
  if (!url) return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

/**
 * Opens an external link in the user's browser. Uses Office.context.ui.openBrowserWindow when the
 * host supports it, else window.open with noopener. Only http(s) URLs are opened.
 */
export function openExternal(url: string): boolean {
  if (!isSafeHttpUrl(url)) return false;
  try {
    if (
      typeof Office !== "undefined" &&
      Office.context?.requirements?.isSetSupported("OpenBrowserWindowApi", "1.1") &&
      Office.context.ui?.openBrowserWindow
    ) {
      Office.context.ui.openBrowserWindow(url);
      return true;
    }
  } catch {
    // fall through
  }
  window.open(url, "_blank", "noopener,noreferrer");
  return true;
}

export interface SelectedCell {
  address: string;
  formula: string;
  value: unknown;
}

/** Reads the active cell (top-left of the selection). */
export async function getSelectedCell(): Promise<SelectedCell | null> {
  if (typeof Excel === "undefined") return null;
  return Excel.run(async (context) => {
    const range = context.workbook.getActiveCell();
    range.load(["address", "formulas", "values"]);
    await context.sync();
    const formula = range.formulas?.[0]?.[0];
    return {
      address: range.address,
      formula: typeof formula === "string" ? formula : String(formula ?? ""),
      value: range.values?.[0]?.[0],
    };
  });
}

/** Calls the handler whenever the selection changes. Returns an unsubscribe function. */
export function onSelectionChanged(handler: () => void): () => void {
  if (typeof Office === "undefined" || !Office.context?.document) return () => undefined;
  const wrapped = () => handler();
  Office.context.document.addHandlerAsync(Office.EventType.DocumentSelectionChanged, wrapped);
  return () => {
    Office.context.document.removeHandlerAsync(Office.EventType.DocumentSelectionChanged, { handler: wrapped });
  };
}

/** Full recalculation, so TAM.RANGE/TAM.SOURCE cells refresh after sign-in. */
export async function recalculateWorkbook(): Promise<void> {
  if (typeof Excel === "undefined") return;
  await Excel.run(async (context) => {
    context.workbook.application.calculate(Excel.CalculationType.full);
    await context.sync();
  });
}
