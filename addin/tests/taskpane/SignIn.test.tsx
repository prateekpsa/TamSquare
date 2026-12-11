// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { isSignedIn, signOut } from "../../src/auth/session";
import { SignIn } from "../../src/taskpane/SignIn";
import { deferred, errorEnvelope, json, mockFetch, tokenResponse } from "../helpers";

beforeEach(() => signOut());
afterEach(() => {
  cleanup();
  signOut();
});

const emailInput = () => screen.getByLabelText("Email") as HTMLInputElement;
const passwordInput = () => screen.getByLabelText("Password") as HTMLInputElement;
const submitButton = () => screen.getByRole("button", { name: /sign/i }) as HTMLButtonElement;

describe("SignIn", () => {
  it("has labelled fields inside a named section and focuses the email field", () => {
    mockFetch(() => json(200, tokenResponse()));
    render(<SignIn />);
    expect(screen.getByRole("region", { name: "Sign in to TamSquare" })).toBeTruthy();
    expect(emailInput().type).toBe("email");
    expect(passwordInput().type).toBe("password");
    expect(emailInput().autocomplete).toBe("username");
    expect(passwordInput().autocomplete).toBe("current-password");
    expect(document.activeElement).toBe(emailInput());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("rejects an empty form without calling the API", async () => {
    const { calls } = mockFetch(() => json(200, tokenResponse()));
    const user = userEvent.setup();
    render(<SignIn />);
    await user.click(submitButton());
    expect((await screen.findByRole("alert")).textContent).toBe("Enter your email and password.");
    expect(calls).toHaveLength(0);
  });

  it("rejects a missing password and a blank email", async () => {
    const { calls } = mockFetch(() => json(200, tokenResponse()));
    const user = userEvent.setup();
    render(<SignIn />);
    await user.type(emailInput(), "analyst@example.com");
    await user.click(submitButton());
    expect((await screen.findByRole("alert")).textContent).toBe("Enter your email and password.");

    await user.clear(emailInput());
    await user.type(emailInput(), "   ");
    await user.type(passwordInput(), "secret");
    await user.click(submitButton());
    expect(screen.getByRole("alert").textContent).toBe("Enter your email and password.");
    expect(calls).toHaveLength(0);
  });

  it("marks both fields invalid and links them to the error", async () => {
    mockFetch(() => json(200, tokenResponse()));
    const user = userEvent.setup();
    render(<SignIn />);
    await user.click(submitButton());
    const alert = await screen.findByRole("alert");
    for (const input of [emailInput(), passwordInput()]) {
      expect(input.getAttribute("aria-invalid")).toBe("true");
      expect(input.getAttribute("aria-describedby")).toBe(alert.id);
    }
  });

  it("submits trimmed email and password, signs in, and clears the password", async () => {
    const { calls } = mockFetch(() => json(200, tokenResponse()));
    const user = userEvent.setup();
    render(<SignIn />);
    await user.type(emailInput(), "  analyst@example.com ");
    await user.type(passwordInput(), "correct horse");
    await user.click(submitButton());
    await waitFor(() => expect(isSignedIn()).toBe(true));
    expect(calls).toHaveLength(1);
    expect(calls[0].method).toBe("POST");
    expect(calls[0].path).toBe("/auth/addin/token");
    expect(calls[0].body).toEqual({ email: "analyst@example.com", password: "correct horse" });
    await waitFor(() => expect(passwordInput().value).toBe(""));
  });

  it("submits with the Enter key from the password field", async () => {
    const { calls } = mockFetch(() => json(200, tokenResponse()));
    const user = userEvent.setup();
    render(<SignIn />);
    await user.type(emailInput(), "analyst@example.com");
    await user.tab();
    expect(document.activeElement).toBe(passwordInput());
    await user.keyboard("secret{Enter}");
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].body).toEqual({ email: "analyst@example.com", password: "secret" });
  });

  it("shows a friendly message for bad credentials and returns focus to the email field", async () => {
    mockFetch(() => errorEnvelope(401, "not_authenticated", "Invalid credentials."));
    const user = userEvent.setup();
    render(<SignIn />);
    await user.type(emailInput(), "analyst@example.com");
    await user.type(passwordInput(), "wrong");
    await user.click(submitButton());
    expect((await screen.findByRole("alert")).textContent).toBe("Email or password is incorrect.");
    expect(isSignedIn()).toBe(false);
    expect(document.activeElement).toBe(emailInput());
    expect(submitButton().disabled).toBe(false);
    // The typed values are kept so the user can correct them.
    expect(emailInput().value).toBe("analyst@example.com");
  });

  it("shows the API message, without the error code, for other API errors", async () => {
    mockFetch(() => errorEnvelope(429, "rate_limited", "Too many attempts."));
    const user = userEvent.setup();
    render(<SignIn />);
    await user.type(emailInput(), "analyst@example.com");
    await user.type(passwordInput(), "x");
    await user.click(submitButton());
    expect((await screen.findByRole("alert")).textContent).toBe("Too many attempts.");
  });

  it("shows a network error when the API is unreachable", async () => {
    mockFetch(() => {
      throw new TypeError("Failed to fetch");
    });
    const user = userEvent.setup();
    render(<SignIn />);
    await user.type(emailInput(), "analyst@example.com");
    await user.type(passwordInput(), "x");
    await user.click(submitButton());
    expect((await screen.findByRole("alert")).textContent).toBe("Cannot reach the TamSquare API. Check your connection.");
    expect(submitButton().disabled).toBe(false);
  });

  it("is disabled and busy while the request is pending, and sends only one request", async () => {
    const gate = deferred<Response>();
    const { calls } = mockFetch(() => gate.promise);
    const user = userEvent.setup();
    render(<SignIn />);
    await user.type(emailInput(), "analyst@example.com");
    await user.type(passwordInput(), "secret");
    await user.click(submitButton());

    await waitFor(() => expect(submitButton().disabled).toBe(true));
    expect(submitButton().textContent).toBe("Signing in…");
    expect(submitButton().getAttribute("aria-busy")).toBe("true");

    // Pressing Enter while pending must not send a second request.
    await user.type(passwordInput(), "{Enter}");
    expect(calls).toHaveLength(1);

    gate.resolve(json(200, tokenResponse()));
    await waitFor(() => expect(isSignedIn()).toBe(true));
  });

  it("clears an earlier error when the form is submitted again", async () => {
    let attempt = 0;
    mockFetch(() => (++attempt === 1 ? errorEnvelope(401, "not_authenticated") : json(200, tokenResponse())));
    const user = userEvent.setup();
    render(<SignIn />);
    await user.type(emailInput(), "analyst@example.com");
    await user.type(passwordInput(), "secret");
    await user.click(submitButton());
    await screen.findByRole("alert");
    await user.click(submitButton());
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    await waitFor(() => expect(isSignedIn()).toBe(true));
  });
});
