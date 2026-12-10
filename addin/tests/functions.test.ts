import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Poll every few milliseconds instead of 5 s so the streaming tests run in real time.
vi.mock("../src/config", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/config")>()),
  POLL_INTERVAL_MS: 5,
}));

import { getAccessToken, isSignedIn, signIn, signOut } from "../src/auth/session";
import {
  CALCULATING_MESSAGE,
  CONFIRM_MESSAGE,
  SIGN_IN_MESSAGE,
  SOURCE_HEADER,
  buildQuestion,
  estimate,
  range,
  source,
} from "../src/functions/functions";
import { deriveIdempotencyKey, resetSessionSalt } from "../src/functions/idempotency";
import { getEstimateForCell, listAwaiting, resetRegistry } from "../src/shared/estimateRegistry";
import {
  ESTIMATE_ID,
  SAM_RESULT,
  TAM_RESULT,
  USER,
  errorEnvelope,
  fakeInvocation,
  json,
  mockFetch,
  signInAs,
  summary,
  tokenResponse,
} from "./helpers";

const QUESTION = "Veterinary practice-management software";
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

let showAsTaskpane: ReturnType<typeof vi.fn>;

beforeEach(() => {
  signOut();
  resetRegistry();
  resetSessionSalt();
  showAsTaskpane = vi.fn(async () => undefined);
  vi.stubGlobal("Office", { addin: { showAsTaskpane } });
});

afterEach(() => {
  signOut();
  vi.unstubAllGlobals();
});

/** Routes POST /estimates and a scripted sequence of /summary statuses. */
function estimateBackend(statuses: Array<() => Response>) {
  let poll = 0;
  return mockFetch((call) => {
    if (call.method === "POST" && call.path === "/estimates") {
      return json(202, { id: ESTIMATE_ID, status: "queued", events_url: `/api/v1/estimates/${ESTIMATE_ID}/events` });
    }
    if (call.path === `/estimates/${ESTIMATE_ID}/summary`) {
      const next = statuses[Math.min(poll, statuses.length - 1)];
      poll += 1;
      return next();
    }
    return errorEnvelope(404, "not_found");
  });
}

describe("TAM.ESTIMATE", () => {
  it("streams calculating → awaiting confirmation → the base TAM number", async () => {
    await signInAs();
    const { calls } = estimateBackend([
      () => json(200, summary("queued")),
      () => json(200, summary("awaiting_confirmation")),
      () => json(200, summary("awaiting_confirmation")),
      () => json(200, summary("running")),
      () => json(200, summary("completed", [TAM_RESULT, SAM_RESULT])),
    ]);
    const { invocation, values } = fakeInvocation();

    estimate(QUESTION, "us", 2026, invocation as unknown as CustomFunctions.StreamingInvocation<any>);
    await vi.waitFor(() => expect(values.at(-1)).toBe(412000000));

    expect(values[0]).toBe(CALCULATING_MESSAGE);
    expect(values).toContain(`${CALCULATING_MESSAGE} (queued)`);
    expect(values).toContain(CONFIRM_MESSAGE);
    expect(values).toContain(`${CALCULATING_MESSAGE} (running)`);
    expect(values.indexOf(CONFIRM_MESSAGE)).toBeLessThan(values.indexOf(412000000));
    expect(typeof values.at(-1)).toBe("number");

    // One estimate created, with an idempotency key, bearer token and the optional args folded in.
    const posts = calls.filter((c) => c.method === "POST");
    expect(posts).toHaveLength(1);
    expect(posts[0].headers["idempotency-key"]).toMatch(UUID_RE);
    expect(posts[0].headers.authorization).toBe("Bearer access-1");
    expect(posts[0].body).toEqual({
      question: `${QUESTION} (geography: US; year: 2026)`,
      confidentiality: "internal",
    });

    // The pane was opened once for confirmation, and the entry cleared after completion.
    expect(showAsTaskpane).toHaveBeenCalledTimes(1);
    expect(listAwaiting()).toEqual([]);
    expect(getEstimateForCell("'Sheet1'!$B$2")).toBe(ESTIMATE_ID);
  });

  it("lists the estimate for the task pane while it awaits confirmation", async () => {
    await signInAs();
    estimateBackend([() => json(200, summary("awaiting_confirmation"))]);
    const { invocation, values } = fakeInvocation("Sheet1!C3");

    estimate(QUESTION, undefined, undefined, invocation as unknown as CustomFunctions.StreamingInvocation<any>);
    await vi.waitFor(() => expect(values.at(-1)).toBe(CONFIRM_MESSAGE));

    expect(listAwaiting()).toEqual([{ id: ESTIMATE_ID, question: QUESTION, address: "Sheet1!C3" }]);
    invocation.onCanceled?.();
  });

  it("does not create a duplicate estimate when the same cell recalculates", async () => {
    await signInAs();
    const { calls } = estimateBackend([() => json(200, summary("completed", [TAM_RESULT]))]);

    for (let i = 0; i < 2; i += 1) {
      const { invocation, values } = fakeInvocation("Sheet1!B2");
      estimate(QUESTION, null as unknown as string, null as unknown as number, invocation as never);
      await vi.waitFor(() => expect(values.at(-1)).toBe(412000000));
    }
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("derives a stable key per cell and question, salted per session", async () => {
    const a = await deriveIdempotencyKey({ question: QUESTION, address: "Sheet1!B2" });
    const again = await deriveIdempotencyKey({ question: `  ${QUESTION}  `, address: "Sheet1!B2" });
    const otherCell = await deriveIdempotencyKey({ question: QUESTION, address: "Sheet1!B3" });
    resetSessionSalt();
    const newSession = await deriveIdempotencyKey({ question: QUESTION, address: "Sheet1!B2" });

    expect(a).toMatch(UUID_RE);
    expect(again).toBe(a);
    expect(otherCell).not.toBe(a);
    expect(newSession).not.toBe(a);
  });

  it("asks the user to sign in, then continues once they do", async () => {
    estimateBackend([() => json(200, summary("completed", [TAM_RESULT]))]);
    const { invocation, values } = fakeInvocation();

    estimate(QUESTION, undefined, undefined, invocation as never);
    await vi.waitFor(() => expect(values.at(-1)).toBe(SIGN_IN_MESSAGE));

    // Signing in through the pane (same module instance in the shared runtime) resumes the cell.
    vi.mocked(fetch).mockImplementationOnce(async () => json(200, tokenResponse()));
    await signIn(USER.email, "correct horse");
    await vi.waitFor(() => expect(values.at(-1)).toBe(412000000));
  });

  it("refreshes once on 401 and retries with the new token", async () => {
    await signInAs("old-access", "refresh-1");
    let summaryCalls = 0;
    const { calls } = mockFetch((call) => {
      if (call.path === "/estimates") return json(202, { id: ESTIMATE_ID, status: "queued", events_url: "" });
      if (call.path === "/auth/addin/refresh") {
        expect(call.body).toEqual({ refresh: "refresh-1" });
        return json(200, tokenResponse("new-access", "refresh-2", false));
      }
      summaryCalls += 1;
      if (call.headers.authorization === "Bearer old-access") return errorEnvelope(401, "not_authenticated");
      return json(200, summary("completed", [TAM_RESULT]));
    });
    const { invocation, values } = fakeInvocation();

    estimate(QUESTION, undefined, undefined, invocation as never);
    await vi.waitFor(() => expect(values.at(-1)).toBe(412000000));

    expect(calls.filter((c) => c.path === "/auth/addin/refresh")).toHaveLength(1);
    expect(summaryCalls).toBe(2);
    expect(getAccessToken()).toBe("new-access");
  });

  it("falls back to sign-in when the refresh is rejected", async () => {
    await signInAs();
    mockFetch((call) => {
      if (call.path === "/estimates") return json(202, { id: ESTIMATE_ID, status: "queued", events_url: "" });
      return errorEnvelope(401, "not_authenticated");
    });
    const { invocation, values } = fakeInvocation();

    estimate(QUESTION, undefined, undefined, invocation as never);
    await vi.waitFor(() => expect(values.at(-1)).toBe(SIGN_IN_MESSAGE));
    expect(isSignedIn()).toBe(false);
    invocation.onCanceled?.();
  });

  it("shows #ERROR with the error code on failure", async () => {
    await signInAs();
    mockFetch(() => errorEnvelope(422, "unprocessable_question", "Question cannot be parsed."));
    const { invocation, values } = fakeInvocation();

    estimate(QUESTION, undefined, undefined, invocation as never);
    await vi.waitFor(() => expect(String(values.at(-1))).toMatch(/^#ERROR unprocessable_question/));
  });

  it("shows #ERROR when the estimate fails", async () => {
    await signInAs();
    estimateBackend([() => json(200, { ...summary("failed"), error_code: "insufficient_data" })]);
    const { invocation, values } = fakeInvocation();

    estimate(QUESTION, undefined, undefined, invocation as never);
    await vi.waitFor(() => expect(String(values.at(-1))).toMatch(/^#ERROR insufficient_data/));
  });

  it("validates arguments before calling the API", () => {
    expect(buildQuestion("short")).toEqual({ ok: false, error: expect.stringMatching(/^#ERROR validation_error/) });
    expect(buildQuestion(QUESTION, "United States")).toMatchObject({ ok: false });
    expect(buildQuestion(QUESTION, "IN", 1999)).toMatchObject({ ok: false });
    expect(buildQuestion(QUESTION, "", "")).toEqual({ ok: true, question: QUESTION });
  });

  it("stops polling when Excel cancels the cell", async () => {
    await signInAs();
    const { calls } = estimateBackend([() => json(200, summary("running"))]);
    const { invocation, values } = fakeInvocation();

    estimate(QUESTION, undefined, undefined, invocation as never);
    await vi.waitFor(() => expect(values.at(-1)).toBe(`${CALCULATING_MESSAGE} (running)`));
    invocation.onCanceled?.();
    const count = calls.length;
    await new Promise((r) => setTimeout(r, 40));
    expect(calls.length).toBeLessThanOrEqual(count + 1);
  });
});

describe("TAM.RANGE", () => {
  it("spills a 1x3 low/base/high of numbers", async () => {
    await signInAs();
    estimateBackend([() => json(200, summary("completed", [TAM_RESULT, SAM_RESULT]))]);

    const tam = await range(ESTIMATE_ID);
    expect(tam).toEqual([[318000000, 412000000, 530000000]]);
    expect(tam).toHaveLength(1);
    expect(tam[0]).toHaveLength(3);

    expect(await range(ESTIMATE_ID, "sam")).toEqual([[100000000.5, 120000000, 150000000]]);
  });

  it("reports a missing measure and a bad id", async () => {
    await signInAs();
    estimateBackend([() => json(200, summary("completed", [TAM_RESULT]))]);
    expect(String((await range(ESTIMATE_ID, "SOM"))[0][0])).toMatch(/^#ERROR not_found/);
    expect(String((await range("not-a-uuid"))[0][0])).toMatch(/^#ERROR validation_error/);
    expect(String((await range(ESTIMATE_ID, "XYZ"))[0][0])).toMatch(/^#ERROR validation_error/);
  });

  it("asks for sign-in when signed out", async () => {
    const { calls } = mockFetch(() => json(200, {}));
    expect(await range(ESTIMATE_ID)).toEqual([[SIGN_IN_MESSAGE]]);
    expect(calls).toHaveLength(0);
  });
});

describe("TAM.SOURCE", () => {
  it("spills a header row then label, value, tier, URL rows", async () => {
    await signInAs();
    const { calls } = mockFetch(() =>
      json(200, {
        results: [
          {
            fact_id: "f1",
            label: "US veterinary establishments",
            value: "33000.000000",
            unit: "establishments",
            currency: null,
            period: "2022",
            geography: "US",
            tier: "A",
            source_name: "Census CBP",
            source_url: "https://www.census.gov/programs-surveys/cbp.html",
          },
          {
            fact_id: "f2",
            label: "Average annual software spend",
            value: "4200.000000",
            unit: null,
            currency: "USD",
            period: "2025",
            geography: "US",
            tier: "C",
            source_name: "Vendor pricing page",
            source_url: null,
          },
        ],
      }),
    );

    const table = await source(ESTIMATE_ID);
    expect(table[0]).toEqual(SOURCE_HEADER);
    expect(table[0]).toEqual(["Label", "Value", "Tier", "URL"]);
    expect(table.slice(1)).toEqual([
      ["US veterinary establishments", 33000, "A", "https://www.census.gov/programs-surveys/cbp.html"],
      ["Average annual software spend", 4200, "C", ""],
    ]);
    expect(table.every((row) => row.length === 4)).toBe(true);
    expect(calls[0].url).toBe(`http://127.0.0.1:8000/api/v1/estimates/${ESTIMATE_ID}/sources?limit=10`);
  });

  it("asks for sign-in when signed out", async () => {
    expect(await source(ESTIMATE_ID)).toEqual([[SIGN_IN_MESSAGE]]);
  });

  it("shows the error code from the envelope", async () => {
    await signInAs();
    mockFetch(() => errorEnvelope(404, "not_found", "Not found."));
    expect(await source(ESTIMATE_ID)).toEqual([["#ERROR not_found: Not found."]]);
  });
});
