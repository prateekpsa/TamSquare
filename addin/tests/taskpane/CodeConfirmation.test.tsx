// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../src/api/errors";
import { confirmCodeMappings, getCodeMappings, searchCodes } from "../../src/api/estimates";
import type { CodeMapping } from "../../src/api/types";
import { openExternal } from "../../src/office/host";
import { listAwaiting, markAwaiting, resetRegistry } from "../../src/shared/estimateRegistry";
import { CodeConfirmation } from "../../src/taskpane/CodeConfirmation";
import { ESTIMATE_ID, deferred } from "../helpers";

vi.mock("../../src/api/estimates", () => ({
  getCodeMappings: vi.fn(),
  confirmCodeMappings: vi.fn(),
  searchCodes: vi.fn(),
}));
vi.mock("../../src/office/host", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../src/office/host")>()),
  openExternal: vi.fn(),
}));

const getMappings = vi.mocked(getCodeMappings);
const confirm = vi.mocked(confirmCodeMappings);
const search = vi.mocked(searchCodes);

const PROPOSED: CodeMapping[] = [
  {
    geography: "US",
    system: "naics_2022",
    code: "541940",
    title: "Veterinary Services",
    confidence: "0.91",
    is_niche: false,
  },
  { geography: "US", system: "naics_2022", code: "513210", title: "Software Publishers", is_niche: true },
];

beforeEach(() => {
  for (const fn of [getMappings, confirm, search, vi.mocked(openExternal)]) fn.mockReset();
  getMappings.mockResolvedValue({ results: PROPOSED });
  confirm.mockResolvedValue({});
  search.mockResolvedValue({ results: [] });
  resetRegistry();
});
afterEach(() => {
  cleanup();
  resetRegistry();
});

async function renderLoaded(props: Partial<Parameters<typeof CodeConfirmation>[0]> = {}) {
  const onBack = props.onBack ?? vi.fn();
  const user = userEvent.setup();
  render(<CodeConfirmation estimateId={ESTIMATE_ID} question="Vet software in the US" onBack={onBack} {...props} />);
  await screen.findByRole("heading", { name: "Proposed mappings" });
  return { user, onBack };
}

const confirmButton = () => screen.getByRole("button", { name: /^Confirm \d+ mapping/ }) as HTMLButtonElement;

describe("CodeConfirmation: loading and proposed mappings", () => {
  it("shows a loading message, then the proposed mappings", async () => {
    const gate = deferred<{ results: CodeMapping[] }>();
    getMappings.mockReturnValue(gate.promise);
    render(<CodeConfirmation estimateId={ESTIMATE_ID} question="Vet software" onBack={() => undefined} />);
    expect(screen.getByText("Loading proposed codes…")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Proposed mappings" })).toBeNull();

    gate.resolve({ results: PROPOSED });
    await screen.findByRole("heading", { name: "Proposed mappings" });
    expect(screen.queryByText("Loading proposed codes…")).toBeNull();
    expect(getMappings).toHaveBeenCalledWith(ESTIMATE_ID);
  });

  it("moves focus to the heading and shows the question", async () => {
    await renderLoaded();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Confirm industry codes" }));
    expect(screen.getByText("Vet software in the US")).toBeTruthy();
  });

  it("lists each proposed mapping with title, confidence and niche state", async () => {
    await renderLoaded();
    const heading = screen.getByRole("heading", { name: "Proposed mappings" });
    const items = within(heading.nextElementSibling as HTMLElement).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    // Code systems by name and confidence as a percentage, not raw ids and fractions.
    expect(items[0].textContent).toContain("541940");
    expect(items[0].textContent).toContain("US · NAICS 2022");
    expect(items[0].textContent).not.toContain("naics_2022");
    expect(items[0].textContent).toContain("Veterinary Services");
    expect(items[0].textContent).toContain("91% confidence");
    expect(items[1].textContent).toContain("513210");
    expect(items[1].textContent).not.toContain("confidence");

    const niche = screen.getAllByRole("checkbox", { name: "Niche code" }) as HTMLInputElement[];
    expect(niche.map((c) => c.checked)).toEqual([false, true]);
    expect(confirmButton().textContent).toBe("Confirm 2 mappings");
  });

  it("prefills the search geography and system from the first proposal", async () => {
    await renderLoaded();
    expect((screen.getByLabelText("Geography") as HTMLInputElement).value).toBe("US");
    expect((screen.getByLabelText("System") as HTMLSelectElement).value).toBe("naics_2022");
  });

  it("shows an empty state and disables confirm when there are no proposals", async () => {
    getMappings.mockResolvedValue({ results: [] });
    await renderLoaded();
    expect(screen.getByText("No mappings. Search for codes below to add some.")).toBeTruthy();
    expect(confirmButton().disabled).toBe(true);
    expect(confirmButton().textContent).toBe("Confirm 0 mappings");
  });

  it("shows the API error when the proposals cannot be loaded", async () => {
    getMappings.mockRejectedValue(new ApiError(404, "not_found", "Estimate not found."));
    render(<CodeConfirmation estimateId={ESTIMATE_ID} onBack={() => undefined} />);
    expect((await screen.findByRole("alert")).textContent).toBe("Estimate not found.");
    expect(screen.queryByText("Loading proposed codes…")).toBeNull();
  });

  it("shows a generic message for an unexpected failure", async () => {
    getMappings.mockRejectedValue(new Error("boom"));
    render(<CodeConfirmation estimateId={ESTIMATE_ID} onBack={() => undefined} />);
    expect((await screen.findByRole("alert")).textContent).toBe("Something went wrong.");
  });

  it("calls onBack and offers the web app link", async () => {
    const { user, onBack } = await renderLoaded();
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(onBack).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("link", { name: /Open in the web app/ }));
    expect(openExternal).toHaveBeenCalledWith(`http://localhost:5173/estimates/${ESTIMATE_ID}`);
  });
});

describe("CodeConfirmation: editing the mappings", () => {
  it("toggles the niche flag with the mouse and with the keyboard", async () => {
    const { user } = await renderLoaded();
    const [first] = screen.getAllByRole("checkbox", { name: "Niche code" }) as HTMLInputElement[];
    await user.click(first);
    expect(first.checked).toBe(true);
    first.focus();
    await user.keyboard(" ");
    expect(first.checked).toBe(false);
  });

  it("sends the toggled niche flag and only the four contract fields", async () => {
    const { user } = await renderLoaded();
    const [first, second] = screen.getAllByRole("checkbox", { name: "Niche code" });
    await user.click(first);
    await user.click(second);
    await user.click(confirmButton());
    await waitFor(() => expect(confirm).toHaveBeenCalledTimes(1));
    expect(confirm).toHaveBeenCalledWith(ESTIMATE_ID, [
      { geography: "US", system: "naics_2022", code: "541940", is_niche: true },
      { geography: "US", system: "naics_2022", code: "513210", is_niche: false },
    ]);
  });

  it("removes a mapping using its descriptive button label", async () => {
    const { user } = await renderLoaded();
    await user.click(screen.getByRole("button", { name: "Remove US NAICS 2022 541940" }));
    expect(screen.queryByText(/541940/)).toBeNull();
    // The removed button had focus; focus continues from the list heading.
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Proposed mappings" }));
    expect(confirmButton().textContent).toBe("Confirm 1 mapping");
    await user.click(confirmButton());
    expect(confirm).toHaveBeenCalledWith(ESTIMATE_ID, [
      { geography: "US", system: "naics_2022", code: "513210", is_niche: true },
    ]);
  });

  it("disables confirm after the last mapping is removed", async () => {
    const { user } = await renderLoaded();
    await user.click(screen.getByRole("button", { name: "Remove US NAICS 2022 541940" }));
    await user.click(screen.getByRole("button", { name: "Remove US NAICS 2022 513210" }));
    expect(confirmButton().disabled).toBe(true);
    expect(screen.getByText(/No mappings/)).toBeTruthy();
    await user.click(confirmButton());
    expect(confirm).not.toHaveBeenCalled();
  });
});

describe("CodeConfirmation: code search", () => {
  const HITS = [
    { system: "naics_2022", code: "541940", title: "Veterinary Services" },
    { system: "naics_2022", code: "112990", title: "Animal Production" },
  ];

  it("searches with the typed query and selected system, and lists the hits", async () => {
    search.mockResolvedValue({ results: HITS });
    const { user } = await renderLoaded();
    await user.selectOptions(screen.getByLabelText("System"), "isic_r4");
    await user.type(screen.getByLabelText("Search codes"), "  animal  ");
    await user.click(screen.getByRole("button", { name: "Search" }));

    const list = await screen.findByRole("list", { name: "Search results" });
    expect(search).toHaveBeenCalledWith("animal", "isic_r4");
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(within(list).getAllByRole("listitem")[1].textContent).toBe("112990 Animal ProductionAdd");
    expect((screen.getByLabelText("System") as HTMLSelectElement).selectedOptions[0].textContent).toBe("ISIC Rev. 4");
  });

  it("submits the search with the Enter key", async () => {
    const { user } = await renderLoaded();
    await user.type(screen.getByLabelText("Search codes"), "vet{Enter}");
    await waitFor(() => expect(search).toHaveBeenCalledWith("vet", "naics_2022"));
  });

  it("ignores a blank query", async () => {
    const { user } = await renderLoaded();
    await user.type(screen.getByLabelText("Search codes"), "   ");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(search).not.toHaveBeenCalled();
    expect(screen.queryByRole("list", { name: "Search results" })).toBeNull();
  });

  it("shows a busy, disabled search button while searching", async () => {
    const gate = deferred<{ results: typeof HITS }>();
    search.mockReturnValue(gate.promise);
    const { user } = await renderLoaded();
    await user.type(screen.getByLabelText("Search codes"), "vet");
    await user.click(screen.getByRole("button", { name: "Search" }));

    const busy = await screen.findByRole("button", { name: "Searching…" });
    expect((busy as HTMLButtonElement).disabled).toBe(true);
    expect(busy.getAttribute("aria-busy")).toBe("true");

    gate.resolve({ results: HITS });
    await screen.findByRole("list", { name: "Search results" });
    expect((screen.getByRole("button", { name: "Search" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("says when nothing was found", async () => {
    search.mockResolvedValue({ results: [] });
    const { user } = await renderLoaded();
    await user.type(screen.getByLabelText("Search codes"), "zzz");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByText("No codes found.")).toBeTruthy();
  });

  it("shows the API error when the search fails and keeps the mappings", async () => {
    search.mockRejectedValue(new ApiError(429, "rate_limited", "Slow down."));
    const { user } = await renderLoaded();
    await user.type(screen.getByLabelText("Search codes"), "vet");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Slow down.");
    expect(confirmButton().textContent).toBe("Confirm 2 mappings");
  });

  it("adds a hit as a non-niche mapping for the typed geography (upper-cased)", async () => {
    search.mockResolvedValue({ results: HITS });
    const { user } = await renderLoaded();
    const geo = screen.getByLabelText("Geography");
    await user.clear(geo);
    await user.type(geo, "in");
    await user.type(screen.getByLabelText("Search codes"), "animal");
    await user.click(screen.getByRole("button", { name: "Search" }));
    await user.click(await screen.findByRole("button", { name: "Add NAICS 2022 112990 Animal Production" }));

    expect(confirmButton().textContent).toBe("Confirm 3 mappings");
    expect(screen.getByText("IN · NAICS 2022").closest("li")?.textContent).toContain("112990");
    // The hit is marked as added and stays focusable.
    const added = screen.getByRole("button", { name: "Added: NAICS 2022 112990 Animal Production" });
    expect(added.textContent).toBe("Added");
    expect(added.getAttribute("aria-disabled")).toBe("true");
    expect(document.activeElement).toBe(added);
    await user.click(confirmButton());
    expect(confirm.mock.calls[0][1]).toContainEqual({
      geography: "IN",
      system: "naics_2022",
      code: "112990",
      is_niche: false,
    });
  });

  it("does not add the same code and geography twice", async () => {
    search.mockResolvedValue({ results: HITS });
    const { user } = await renderLoaded();
    await user.type(screen.getByLabelText("Search codes"), "vet");
    await user.click(screen.getByRole("button", { name: "Search" }));
    // US / naics_2022 / 541940 is already proposed, so its hit shows as added.
    const added = await screen.findByRole("button", { name: "Added: NAICS 2022 541940 Veterinary Services" });
    expect(added.getAttribute("aria-disabled")).toBe("true");
    await user.click(added);
    expect(confirmButton().textContent).toBe("Confirm 2 mappings");
  });

  it("asks for a valid geography before adding a code", async () => {
    search.mockResolvedValue({ results: HITS });
    const { user } = await renderLoaded();
    await user.clear(screen.getByLabelText("Geography"));
    await user.type(screen.getByLabelText("Search codes"), "animal");
    await user.click(screen.getByRole("button", { name: "Search" }));
    await user.click(await screen.findByRole("button", { name: /^Add NAICS 2022 112990/ }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("Enter the geography (ISO country code) the code applies to.");
    // The error belongs to the Geography field.
    const geo = screen.getByLabelText("Geography");
    expect(geo.getAttribute("aria-invalid")).toBe("true");
    expect(geo.getAttribute("aria-describedby")).toBe(alert.id);
    expect(confirmButton().textContent).toBe("Confirm 2 mappings");
  });

  it("clears the geography error after a successful add", async () => {
    search.mockResolvedValue({ results: HITS });
    const { user } = await renderLoaded();
    const geo = screen.getByLabelText("Geography");
    await user.clear(geo);
    await user.type(screen.getByLabelText("Search codes"), "animal");
    await user.click(screen.getByRole("button", { name: "Search" }));
    const add = await screen.findByRole("button", { name: /^Add NAICS 2022 112990/ });
    await user.click(add);
    await screen.findByRole("alert");
    await user.type(geo, "US");
    await user.click(add);
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(confirmButton().textContent).toBe("Confirm 3 mappings");
  });
});

describe("CodeConfirmation: confirming", () => {
  it("confirms, clears the estimate from the awaiting list and shows success", async () => {
    act(() => {
      markAwaiting({ id: ESTIMATE_ID, question: "Vet software", address: "Sheet1!B2" });
    });
    expect(listAwaiting()).toHaveLength(1);
    const { user } = await renderLoaded();
    await user.click(confirmButton());

    const success = await screen.findByRole("heading", { name: "Codes confirmed" });
    expect(document.activeElement).toBe(success);
    expect(screen.getByText(/The estimate is running/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Back to sources" })).toBeTruthy();
    expect(listAwaiting()).toHaveLength(0);
    // The editing form is replaced by the success message.
    expect(screen.queryByRole("heading", { name: "Proposed mappings" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Confirm \d+ mapping/ })).toBeNull();
  });

  it("is disabled and busy while the request is in flight, and sends one request", async () => {
    const gate = deferred<unknown>();
    confirm.mockReturnValue(gate.promise);
    const { user } = await renderLoaded();
    await user.click(confirmButton());

    const busy = await screen.findByRole("button", { name: "Confirming…" });
    expect((busy as HTMLButtonElement).disabled).toBe(true);
    expect(busy.getAttribute("aria-busy")).toBe("true");
    await user.click(busy);
    expect(confirm).toHaveBeenCalledTimes(1);

    gate.resolve({});
    await screen.findAllByText(/Codes confirmed/);
  });

  it.each([
    [400, "validation_error", "At least one mapping is required."],
    [409, "invalid_state", "The estimate is not awaiting confirmation."],
  ])("shows the %i error and keeps the form so the user can retry", async (status, code, message) => {
    act(() => {
      markAwaiting({ id: ESTIMATE_ID, question: "Vet software", address: null });
    });
    confirm.mockRejectedValueOnce(new ApiError(status, code, message));
    const { user } = await renderLoaded();
    await user.click(confirmButton());

    expect((await screen.findByRole("alert")).textContent).toBe(message);
    // Still awaiting, still editable, button usable again.
    expect(listAwaiting()).toHaveLength(1);
    expect(screen.getByRole("heading", { name: "Proposed mappings" })).toBeTruthy();
    expect(confirmButton().disabled).toBe(false);

    // A retry that succeeds clears the error.
    await user.click(confirmButton());
    await screen.findAllByText(/Codes confirmed/);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(listAwaiting()).toHaveLength(0);
  });

  it("shows a network error and allows a retry", async () => {
    confirm.mockRejectedValueOnce(new ApiError(0, "network_error", "Cannot reach the TamSquare API. Check your connection."));
    const { user } = await renderLoaded();
    await user.click(confirmButton());
    expect((await screen.findByRole("alert")).textContent).toBe("Cannot reach the TamSquare API. Check your connection.");
    expect(confirmButton().disabled).toBe(false);
  });
});
