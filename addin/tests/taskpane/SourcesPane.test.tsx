// @vitest-environment jsdom
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../src/api/errors";
import { getEstimateSources, getEstimateSummary } from "../../src/api/estimates";
import type { EstimateSummary, SourceRow } from "../../src/api/types";
import { openExternal } from "../../src/office/host";
import { SourcesPane } from "../../src/taskpane/SourcesPane";
import { ESTIMATE_ID, SAM_RESULT, TAM_RESULT, deferred } from "../helpers";

vi.mock("../../src/api/estimates", () => ({
  getEstimateSummary: vi.fn(),
  getEstimateSources: vi.fn(),
}));
vi.mock("../../src/office/host", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../src/office/host")>()),
  openExternal: vi.fn(),
}));

const getSummary = vi.mocked(getEstimateSummary);
const getSources = vi.mocked(getEstimateSources);

const OTHER_ID = "9a9a9a9a-2222-4333-8444-555566667777";

function source(overrides: Partial<SourceRow> = {}): SourceRow {
  return {
    fact_id: "f1",
    label: "US veterinary services receipts",
    value: "412000000.500000",
    unit: "USD",
    currency: "USD",
    period: "2022",
    geography: "US",
    tier: "A",
    source_name: "US Census Bureau",
    source_url: "https://www.census.gov/data/tables/service-annual.html",
    ...overrides,
  };
}

function summary(status: EstimateSummary["status"], results: EstimateSummary["results"] = []): EstimateSummary {
  return { id: ESTIMATE_ID, status, results };
}

beforeEach(() => {
  for (const fn of [getSummary, getSources, vi.mocked(openExternal)]) fn.mockReset();
  getSummary.mockResolvedValue(summary("completed", [TAM_RESULT as never, SAM_RESULT as never]));
  getSources.mockResolvedValue({ results: [source()] });
});
afterEach(cleanup);

function renderPane(estimateId: string | null = ESTIMATE_ID, address: string | null = "Sheet1!B2") {
  const onConfirmCodes = vi.fn();
  const view = render(<SourcesPane estimateId={estimateId} address={address} onConfirmCodes={onConfirmCodes} />);
  return { ...view, onConfirmCodes, user: userEvent.setup() };
}

describe("SourcesPane: nothing selected", () => {
  it("asks the user to select a cell and makes no API call", () => {
    renderPane(null, null);
    expect(screen.getByRole("heading", { name: "Sources for the selected cell" })).toBeTruthy();
    expect(screen.getByText(/Select a cell\./)).toBeTruthy();
    expect(screen.getByText(/Select a TAM\.ESTIMATE, TAM\.RANGE or TAM\.SOURCE cell/)).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
    expect(getSummary).not.toHaveBeenCalled();
  });

  it("names the selected cell when it has no estimate", () => {
    renderPane(null, "Sheet1!C4");
    expect(screen.getByText("Sheet1!C4")).toBeTruthy();
    expect(screen.getByText("This cell has no TamSquare estimate.")).toBeTruthy();
    expect(screen.getByText(/Select a TAM\.ESTIMATE, TAM\.RANGE or TAM\.SOURCE cell/)).toBeTruthy();
    expect(getSummary).not.toHaveBeenCalled();
  });
});

describe("SourcesPane: loading and errors", () => {
  it("shows a loading message and marks the live region busy", async () => {
    const gate = deferred<EstimateSummary>();
    getSummary.mockReturnValue(gate.promise);
    renderPane();
    expect(await screen.findByText("Loading estimate…")).toBeTruthy();
    expect(screen.getByText("Loading estimate…").parentElement?.getAttribute("aria-busy")).toBe("true");
    // No links or results while loading.
    expect(screen.queryByRole("link")).toBeNull();

    gate.resolve(summary("running"));
    await screen.findByText("running");
    expect(screen.queryByText("Loading estimate…")).toBeNull();
  });

  it("shows the API error in an alert and still offers reload and the web app link", async () => {
    getSummary.mockRejectedValue(new ApiError(429, "rate_limited", "Too many requests."));
    renderPane();
    // The API message only: error codes are for logs, not for people.
    expect((await screen.findByRole("alert")).textContent).toBe("Too many requests.");
    expect(screen.getByRole("button", { name: "Reload" })).toBeTruthy();
    expect(screen.getByRole("link", { name: /Open in the TamSquare web app/ })).toBeTruthy();
  });

  it("shows a generic message for non-API failures", async () => {
    getSummary.mockRejectedValue(new Error("boom"));
    renderPane();
    expect((await screen.findByRole("alert")).textContent).toBe("Could not load this estimate.");
  });

  it("shows an error when the sources request fails after the summary succeeded", async () => {
    getSources.mockRejectedValue(new ApiError(0, "network_error", "Cannot reach the TamSquare API. Check your connection."));
    renderPane();
    expect((await screen.findByRole("alert")).textContent).toBe("Cannot reach the TamSquare API. Check your connection.");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("recovers on Reload", async () => {
    getSummary.mockRejectedValueOnce(new ApiError(503, "dependency_unavailable", "Try later."));
    const { user } = renderPane();
    await screen.findByRole("alert");
    await user.click(screen.getByRole("button", { name: "Reload" }));
    await screen.findByRole("table");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(getSummary).toHaveBeenCalledTimes(2);
  });
});

describe("SourcesPane: completed estimate", () => {
  it("shows the result table with formatted, accessible values", async () => {
    renderPane();
    const table = await screen.findByRole("table", { name: "Results (range low, base, high)" });
    const headers = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    expect(headers).toEqual(["Measure", "Low", "Base", "High", "Grade"]);
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByRole("rowheader").textContent).toBe("TAM");
    expect(within(rows[0]).getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "318,000,000",
      "USD 412,000,000",
      "530,000,000",
      "B",
    ]);
    // Decimal strings are shown as given, not rounded through floating point.
    expect(within(rows[1]).getAllByRole("cell")[0].textContent).toBe("100,000,000.5");
    expect(screen.getByText("completed")).toBeTruthy();
  });

  it("shows the horizon for forecast results", async () => {
    getSummary.mockResolvedValue(summary("completed", [{ ...TAM_RESULT, horizon_years: 5 } as never]));
    renderPane();
    expect((await screen.findByRole("rowheader")).textContent).toBe("TAM (5 y)");
  });

  it("requests the top 10 sources for the selected estimate", async () => {
    renderPane();
    await screen.findByRole("heading", { name: "Top sources" });
    expect(getSummary).toHaveBeenCalledWith(ESTIMATE_ID);
    expect(getSources).toHaveBeenCalledWith(ESTIMATE_ID, 10);
  });

  it("lists sources with tier badges, formatted values and metadata", async () => {
    getSources.mockResolvedValue({
      results: [
        source(),
        source({ fact_id: "f2", label: "Trade press estimate", tier: "D", value: "5", unit: null, currency: null, period: null, geography: null }),
      ],
    });
    renderPane();
    const heading = await screen.findByRole("heading", { name: "Top sources" });
    const list = heading.nextElementSibling as HTMLElement;
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(2);

    expect(within(items[0]).getByLabelText("Tier A: Official statistics").textContent).toBe("A");
    expect(items[0].textContent).toContain("US veterinary services receipts");
    // The currency is shown once even when the unit repeats it.
    expect(items[0].textContent).toContain("USD 412,000,000.5 · 2022 · US");

    expect(within(items[1]).getByLabelText("Tier D: Press or figure without traceable method").textContent).toBe("D");
    expect(items[1].textContent).toContain("Trade press estimate");
    expect(items[1].textContent).toContain("5");
    expect(items[1].textContent).not.toContain("·");
  });

  it("falls back to an unknown-tier label for an unexpected tier", async () => {
    getSources.mockResolvedValue({ results: [source({ tier: "Z" as never })] });
    renderPane();
    const badge = await screen.findByLabelText("Tier Z: Unknown tier");
    expect(badge.className).toContain("tier-unknown");
  });

  it("opens a source link through the Office host with an accessible name", async () => {
    const { user } = renderPane();
    const link = await screen.findByRole("link", { name: /US Census Bureau: open source for US veterinary services receipts/ });
    expect(link.getAttribute("href")).toBe("https://www.census.gov/data/tables/service-annual.html");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    await user.click(link);
    expect(openExternal).toHaveBeenCalledWith("https://www.census.gov/data/tables/service-annual.html");
  });

  it("opens a source link from the keyboard", async () => {
    const { user } = renderPane();
    const link = await screen.findByRole("link", { name: /US Census Bureau/ });
    link.focus();
    await user.keyboard("{Enter}");
    expect(openExternal).toHaveBeenCalledTimes(1);
  });

  it("shows the source name as plain text when it has no URL or an unsafe URL", async () => {
    getSources.mockResolvedValue({
      results: [
        source({ fact_id: "a", source_name: "No URL Inc", source_url: null }),
        source({ fact_id: "b", source_name: "Script Corp", source_url: "javascript:alert(1)" }),
      ],
    });
    renderPane();
    await screen.findByText("No URL Inc");
    expect(screen.getByText("Script Corp")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /No URL Inc|Script Corp/ })).toBeNull();
  });

  it("links to the web app estimate page", async () => {
    const { user } = renderPane();
    await user.click(await screen.findByRole("link", { name: /Open in the TamSquare web app/ }));
    expect(openExternal).toHaveBeenCalledWith(`http://localhost:5173/estimates/${ESTIMATE_ID}`);
  });

  it("says when no sources were returned", async () => {
    getSources.mockResolvedValue({ results: [] });
    renderPane();
    expect(await screen.findByText("No sources returned.")).toBeTruthy();
  });
});

describe("SourcesPane: estimates that are not complete", () => {
  it("shows the running status without fetching sources", async () => {
    getSummary.mockResolvedValue(summary("running"));
    renderPane();
    expect(await screen.findByText("running")).toBeTruthy();
    expect(getSources).not.toHaveBeenCalled();
    expect(screen.queryByRole("heading", { name: "Top sources" })).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows a failed estimate with a generic reason when there is no error code", async () => {
    getSummary.mockResolvedValue(summary("failed"));
    renderPane();
    expect(await screen.findByText("failed")).toBeTruthy();
    expect(screen.getByText(/The estimate stopped before it could finish\./)).toBeTruthy();
  });

  it("explains why an estimate failed from its error code", async () => {
    getSummary.mockResolvedValue({ ...summary("failed"), error_code: "insufficient_data" });
    renderPane();
    expect(await screen.findByText(/There was not enough reliable evidence/)).toBeTruthy();
    expect(screen.queryByText(/insufficient_data/)).toBeNull();
  });

  it("checks a running estimate again every 5 seconds until it completes", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      getSummary.mockResolvedValueOnce(summary("running"));
      getSummary.mockResolvedValueOnce(summary("running"));
      renderPane();
      await screen.findByText("running");
      expect(getSummary).toHaveBeenCalledTimes(1);

      await vi.advanceTimersByTimeAsync(5000);
      await waitFor(() => expect(getSummary).toHaveBeenCalledTimes(2));
      // Polling does not blank the pane with a loading state.
      expect(screen.queryByText("Loading estimate…")).toBeNull();

      await vi.advanceTimersByTimeAsync(5000);
      await screen.findByRole("table");
      expect(getSummary).toHaveBeenCalledTimes(3);
      expect(getSources).toHaveBeenCalledWith(ESTIMATE_ID, 10);
      expect(screen.getByText("Estimate completed.")).toBeTruthy();

      // Completed: no more polling.
      await vi.advanceTimersByTimeAsync(15000);
      expect(getSummary).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("stops polling when the pane unmounts", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      getSummary.mockResolvedValue(summary("running"));
      const { unmount } = renderPane();
      await screen.findByText("running");
      unmount();
      await vi.advanceTimersByTimeAsync(15000);
      expect(getSummary).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("offers code confirmation for an estimate awaiting confirmation", async () => {
    getSummary.mockResolvedValue(summary("awaiting_confirmation"));
    const { user, onConfirmCodes } = renderPane();
    expect(await screen.findByText("awaiting confirmation")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Confirm industry codes" }));
    expect(onConfirmCodes).toHaveBeenCalledWith(ESTIMATE_ID);
    expect(getSources).not.toHaveBeenCalled();
  });

  it("does not offer code confirmation for a completed estimate", async () => {
    renderPane();
    await screen.findByRole("table");
    expect(screen.queryByRole("button", { name: "Confirm industry codes" })).toBeNull();
  });
});

describe("SourcesPane: selection changes", () => {
  it("loads the new estimate when the selection changes and clears it when deselected", async () => {
    const { rerender, onConfirmCodes } = renderPane();
    await screen.findByRole("table");

    getSummary.mockResolvedValue({ ...summary("running"), id: OTHER_ID });
    rerender(<SourcesPane estimateId={OTHER_ID} address="Sheet1!B3" onConfirmCodes={onConfirmCodes} />);
    await screen.findByText("running");
    expect(getSummary).toHaveBeenLastCalledWith(OTHER_ID);
    expect(screen.queryByRole("table")).toBeNull();

    rerender(<SourcesPane estimateId={null} address="Sheet1!B4" onConfirmCodes={onConfirmCodes} />);
    await waitFor(() => expect(screen.queryByText("running")).toBeNull());
    expect(screen.getByText("Sheet1!B4")).toBeTruthy();
  });

  it("ignores a slow response for a cell that is no longer selected", async () => {
    const slow = deferred<EstimateSummary>();
    getSummary.mockReturnValueOnce(slow.promise);
    const { rerender, onConfirmCodes } = renderPane();

    getSummary.mockResolvedValue({ ...summary("running"), id: OTHER_ID });
    rerender(<SourcesPane estimateId={OTHER_ID} address="Sheet1!B3" onConfirmCodes={onConfirmCodes} />);
    await screen.findByText("running");

    slow.resolve(summary("completed", [TAM_RESULT as never]));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.getByText("running")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });
});
