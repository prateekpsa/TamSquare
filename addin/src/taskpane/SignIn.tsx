import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../api/errors";
import { signIn } from "../auth/session";
import { WEB_APP_BASE } from "../config";
import { describeError } from "./errors";
import { ExternalLink } from "./ExternalLink";

export function SignIn() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const emailRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    emailRef.current?.focus();
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setError(null);
    if (!email.trim() || !password) {
      setError("Enter your email and password.");
      return;
    }
    setPending(true);
    try {
      await signIn(email.trim(), password);
      // The session listener in App switches the view; clear the password from component state.
      setPassword("");
    } catch (err) {
      setError(
        err instanceof ApiError && err.code === "invalid_credentials"
          ? "Email or password is incorrect."
          : describeError(err, "Sign-in failed."),
      );
      setPending(false);
      emailRef.current?.focus();
    }
  }

  return (
    <section aria-labelledby="signin-heading" className="section signin">
      <h2 id="signin-heading">Sign in to TamSquare</h2>
      <p className="lede">TAM, SAM and SOM estimates in your workbook, with the sources behind every number.</p>
      <form onSubmit={onSubmit} noValidate className="stack">
        <div className="field">
          <label htmlFor="signin-email">Email</label>
          <input
            id="signin-email"
            ref={emailRef}
            type="email"
            autoComplete="username"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? "signin-error" : undefined}
          />
        </div>
        <div className="field">
          <label htmlFor="signin-password">Password</label>
          <input
            id="signin-password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? "signin-error" : undefined}
          />
        </div>
        {error && (
          <p id="signin-error" role="alert" className="callout callout-danger">
            {error}
          </p>
        )}
        <button type="submit" className="primary block" disabled={pending} aria-busy={pending}>
          {pending ? "Signing in…" : "Sign in"}
        </button>
      </form>
      <p className="footnote">Your session lasts until you sign out or close the workbook.</p>
      <p className="footnote">
        <ExternalLink href={WEB_APP_BASE}>Open the TamSquare web app</ExternalLink>
      </p>
    </section>
  );
}
