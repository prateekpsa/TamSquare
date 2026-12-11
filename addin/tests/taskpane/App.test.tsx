// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../src/api/errors";
import {
  confirmCodeMappings,
  getCodeMappings,
  getEstimateSources,
  getEstimateSummary,
  searchCodes,
} from "../../src/api/estimates";
import { getUser, isSignedIn, signIn, signOut } from "../../src/auth/session";
import { getSelectedCell, onSelectionChanged, recalculateWorkbook } from "../../src/office/host";
import { markAwaiting, rememberEstimate, resetRegistry } from "../../src/shared/estimateRegistry";
import { App } from "../../src/taskpane/App";
import { ESTIMATE_ID, TAM_RESULT, USER, deferred, errorEnvelope, json, mockFetch, tokenResponse } from "../helpers";

vi.mock("../../src/api/estimates", () => ({
  getEstimateSummary: vi.fn(),
  getEstimateSources: vi.fn(),
  getCodeMappings: vi.fn(),
  confirmCodeMappings: vi.fn(),
  searchCodes: vi.fn(),
}));
vi.mock("../../src/office/host", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../src/office/host")>()),
  openExternal: vi.fn(),
  getSelectedCell: vi.fn(),
  onSelectionChanged: vi.fn(),
  recalculateWorkbook: vi.fn(),
}));

const getSummary = vi.mocked(getEstimateSummary);
const getSources = vi.mocked(getEstimateSources);
const getMappings = vi.mocked(getCodeMappings);
const confirm = vi.mocked(confirmCodeMappings);
const search = vi.mocked(searchCodes);
const selectedCell = vi.mocked(getSelectedCell);
const onSelection = vi.mocked(onSelectionChanged);
const recalc = vi.mocked(recalculateWorkbook);

let selectionHandler: (() => void) | undefined;
const unsubscribeSelection = vi.fn();

beforeEach(() => {
  for (const fn of [getSummary, getSources, getMappings, confirm, search, selectedCell, onSelection, recalc]) {
    fn.mockReset();
  }
  unsubscribeSelection.mockReset();
  selectionHandler = undefined;
  signOut();
  resetRegistry();
  selectedCell.mockResolvedValue({ address: "Sheet1!A1", formula: "", value: "" });
  onSelection.mockImplementation((handler) => {
    selectionHandler = handler;
    return unsubscribeSelection;
  });
  recalc.mockResolvedValue(undefined);
  getSummary.mockResolvedValue({ id: ESTIMATE_ID, status: "completed", results: [TAM_RESULT as never] });
  getSources.mockResolvedValue({ results: [] });
  getMappings.mockResolvedValue({
    results: [{ geography: "US", system: "naics_2022", code: "541940", title: "Veterinary Services", is_niche: false }],
  });
  confirm.mockResolvedValue({});
});
afterEach(() => {
  cleanup();
  signOut();
  resetRegistry();
});

/** Signs in through the real session module (fetch mocked), then renders the pane. */
async function renderSignedIn(user: Partial<typeof USER> = {}) {
  mockFetch(() => json(200, { ...tokenResponse(), user: { ...USER, ...user } }));
  await signIn(USER.email, "correct horse");
  const view = render(<App />);
  return Object.assign(userEvent.setup(), { view });
}

describe("App: signed out", () => {
  it("shows the heading and the sign-in form, not the signed-in view", () => {
    render(<App />);
    expect(screen.getByRole("heading", { level: 1, name: "TamSquare" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Sign in to TamSquare" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Sources for the selected cell" })).toBeNull();
    expect(selectedCell).not.toHaveBeenCalled();
  });

  it("switches to the signed-in view after a successful sign-in", async () => {
    mockFetch(() => json(200, tokenResponse()));
    const user = userEvent.setup();
    render(<App />);
    await user.type(screen.getByLabelText("Email"), "analyst@example.com");
    await user.type(screen.getByLabelText("Password"), "correct horse");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Analyst")).toBeTruthy();
    expect(screen.queryByLabelText("Password")).toBeNull();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    // Focus moves from the vanished form to the first section heading, not to <body>.
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Sources for the selected cell" }));
  });

  it("stays on the form and shows the error when sign-in fails", async () => {
    mockFetch(() => errorEnvelope(401, "not_authenticated"));
    const user = userEvent.setup();
    render(<App />);
    await user.type(screen.getByLabelText("Email"), "analyst@example.com");
    await user.type(screen.getByLabelText("Password"), "nope");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Email or password is incorrect.");
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  });
});

describe("App: signed in", () => {
  it("greets the user by display name, or by email when there is none", async () => {
    await renderSignedIn();
    expect(screen.getByText(/Signed in as/).textContent).toBe("Signed in as Analyst");
    cleanup();
    signOut();

    await renderSignedIn({ display_name: "" });
    expect(screen.getByText(/Signed in as/).textContent).toBe("Signed in as analyst@example.com");
  });

  it("hides 'Codes to confirm' when nothing is waiting", async () => {
    await renderSignedIn();
    expect(screen.queryByRole("heading", { name: "Codes to confirm" })).toBeNull();
  });

  it("lists estimates waiting for codes, with the cell address", async () => {
    await renderSignedIn();
    act(() => {
      markAwaiting({ id: ESTIMATE_ID, question: "Vet software in the US", address: "Sheet1!B2" });
      markAwaiting({ id: "2f2f2f2f-1111-4222-8333-444455556666", question: "Pet food in India", address: null });
    });
    const section = screen.getByRole("region", { name: "Codes to confirm" });
    const items = within(section).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("Vet software in the US");
    expect(items[0].textContent).toContain("Sheet1!B2");
    expect(items[1].textContent).toContain("Pet food in India");
    expect(items[1].textContent).not.toContain("Sheet1!");
    expect(within(section).getAllByRole("button", { name: "Review codes" })).toHaveLength(2);
  });

  it("opens code confirmation from the list and returns with Back", async () => {
    const user = await renderSignedIn();
    act(() => {
      markAwaiting({ id: ESTIMATE_ID, question: "Vet software in the US", address: "Sheet1!B2" });
    });
    await user.click(screen.getByRole("button", { name: "Review codes" }));

    expect(await screen.findByRole("heading", { name: "Confirm industry codes" })).toBeTruthy();
    expect(screen.getByText("Vet software in the US")).toBeTruthy();
    expect(getMappings).toHaveBeenCalledWith(ESTIMATE_ID);
    expect(screen.queryByRole("heading", { name: "Codes to confirm" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("heading", { name: "Codes to confirm" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    // Focus returns to the button that opened the view.
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Review codes" }));
  });

  it("removes the estimate from the list once its codes are confirmed", async () => {
    const user = await renderSignedIn();
    act(() => {
      markAwaiting({ id: ESTIMATE_ID, question: "Vet software in the US", address: "Sheet1!B2" });
    });
    await user.click(screen.getByRole("button", { name: "Review codes" }));
    await user.click(await screen.findByRole("button", { name: "Confirm 1 mapping" }));
    await screen.findAllByText(/Codes confirmed/);
    expect(confirm).toHaveBeenCalledWith(ESTIMATE_ID, [
      { geography: "US", system: "naics_2022", code: "541940", is_niche: false },
    ]);

    await user.click(screen.getByRole("button", { name: "Back to sources" }));
    expect(screen.queryByRole("heading", { name: "Codes to confirm" })).toBeNull();
    // The Review codes button is gone, so focus lands on the sources heading.
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Sources for the selected cell" }));
  });

  it("shows the confirmation error from the API inside the confirmation view", async () => {
    confirm.mockRejectedValue(new ApiError(409, "invalid_state", "Not awaiting confirmation."));
    const user = await renderSignedIn();
    act(() => {
      markAwaiting({ id: ESTIMATE_ID, question: "Vet software", address: null });
    });
    await user.click(screen.getByRole("button", { name: "Review codes" }));
    await user.click(await screen.findByRole("button", { name: "Confirm 1 mapping" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Not awaiting confirmation.");
  });

  it("signs out: shows the form again and clears the session", async () => {
    const user = await renderSignedIn();
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("region", { name: "Sign in to TamSquare" })).toBeTruthy();
    expect(isSignedIn()).toBe(false);
    expect(getUser()).toBeNull();
    expect(screen.queryByText(/Signed in as/)).toBeNull();
  });

  it("returns to the form when the session ends elsewhere (for example a failed token refresh)", async () => {
    await renderSignedIn();
    act(() => signOut());
    expect(await screen.findByRole("region", { name: "Sign in to TamSquare" })).toBeTruthy();
  });

  it("shows the sign-in form on the next sign-in without stale confirmation state", async () => {
    const user = await renderSignedIn();
    act(() => {
      markAwaiting({ id: ESTIMATE_ID, question: "Vet software", address: null });
    });
    await user.click(screen.getByRole("button", { name: "Review codes" }));
    await screen.findByRole("heading", { name: "Confirm industry codes" });
    act(() => signOut());
    expect(await screen.findByRole("region", { name: "Sign in to TamSquare" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Confirm industry codes" })).toBeNull();
  });
});

describe("App: selected cell", () => {
  it("prompts to select a cell when it has no estimate", async () => {
    await renderSignedIn();
    expect(await screen.findByText("Sheet1!A1")).toBeTruthy();
    expect(getSummary).not.toHaveBeenCalled();
  });

  it("shows sources for a TAM.RANGE cell whose formula holds the estimate id", async () => {
    selectedCell.mockResolvedValue({
      address: "Sheet1!D2",
      formula: `=TAM.RANGE("${ESTIMATE_ID}")`,
      value: 412000000,
    });
    await renderSignedIn();
    expect(await screen.findByRole("table")).toBeTruthy();
    expect(getSummary).toHaveBeenCalledWith(ESTIMATE_ID);
    expect(screen.getByText("Sheet1!D2")).toBeTruthy();
  });

  it("finds the estimate behind a TAM.ESTIMATE cell through the registry", async () => {
    selectedCell.mockResolvedValue({ address: "Sheet1!B2", formula: `=TAM.ESTIMATE("Vet software")`, value: 1 });
    rememberEstimate("key-1", ESTIMATE_ID, "'Sheet1'!$B$2");
    await renderSignedIn();
    await screen.findByRole("table");
    expect(getSummary).toHaveBeenCalledWith(ESTIMATE_ID);
  });

  it("updates when the selection changes and unsubscribes on unmount", async () => {
    const { view } = await renderSignedIn();
    await screen.findByText("Sheet1!A1");
    expect(onSelection).toHaveBeenCalledTimes(1);

    selectedCell.mockResolvedValue({ address: "Sheet1!E5", formula: `=TAM.SOURCE("${ESTIMATE_ID}")`, value: "" });
    act(() => selectionHandler?.());
    expect(await screen.findByText("Sheet1!E5")).toBeTruthy();
    await screen.findByRole("table");

    view.unmount();
    expect(unsubscribeSelection).toHaveBeenCalledTimes(1);
  });

  it("keeps working when the selection cannot be read", async () => {
    selectedCell.mockRejectedValue(new Error("cell is being edited"));
    await renderSignedIn();
    expect(screen.getByRole("heading", { name: "Sources for the selected cell" })).toBeTruthy();
    expect(screen.getByText("Select a cell.", { exact: false })).toBeTruthy();
  });

  it("opens code confirmation from the sources pane for the selected estimate", async () => {
    selectedCell.mockResolvedValue({ address: "Sheet1!B2", formula: `=TAM.RANGE("${ESTIMATE_ID}")`, value: "" });
    getSummary.mockResolvedValue({ id: ESTIMATE_ID, status: "awaiting_confirmation", results: [] });
    const user = await renderSignedIn();
    await user.click(await screen.findByRole("button", { name: "Confirm industry codes" }));
    expect(await screen.findByRole("heading", { name: "Confirm industry codes", level: 2 })).toBeTruthy();
    expect(getMappings).toHaveBeenCalledWith(ESTIMATE_ID);
  });
});

describe("App: Refresh TAM cells", () => {
  it("recalculates the workbook and announces the result politely", async () => {
    const gate = deferred<void>();
    recalc.mockReturnValue(gate.promise);
    const user = await renderSignedIn();
    await user.click(screen.getByRole("button", { name: "Refresh TAM cells" }));
    const status = await screen.findByText("Recalculating…");
    expect(status.getAttribute("aria-live")).toBe("polite");
    gate.resolve();
    await screen.findByText("Recalculated.");
    expect(recalc).toHaveBeenCalledTimes(1);
  });

  it("reports a failed recalculation", async () => {
    recalc.mockRejectedValue(new Error("Excel is busy"));
    const user = await renderSignedIn();
    await user.click(screen.getByRole("button", { name: "Refresh TAM cells" }));
    expect(await screen.findByText("Recalculation failed.")).toBeTruthy();
    await waitFor(() => expect(recalc).toHaveBeenCalledTimes(1));
  });
});
