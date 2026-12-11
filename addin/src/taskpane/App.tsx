import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { getUser, signOut, subscribe } from "../auth/session";
import { getSelectedCell, onSelectionChanged, recalculateWorkbook } from "../office/host";
import { getEstimateForCell, listAwaiting, subscribeRegistry } from "../shared/estimateRegistry";
import { CodeConfirmation } from "./CodeConfirmation";
import { RefreshIcon } from "./icons";
import { SignIn } from "./SignIn";
import { SourcesPane } from "./SourcesPane";
import { estimateIdFromCell } from "./format";

/** How long "Recalculated." stays on screen. Failures stay until the next attempt. */
const RECALC_NOTICE_MS = 5000;

function useSelectedCell() {
  const [selection, setSelection] = useState<{ address: string | null; estimateId: string | null }>({
    address: null,
    estimateId: null,
  });

  const refresh = useCallback(async () => {
    try {
      const cell = await getSelectedCell();
      if (!cell) return;
      setSelection({ address: cell.address, estimateId: estimateIdFromCell(cell, getEstimateForCell) });
    } catch {
      // Selection reads can fail while the user edits a cell; the next change event retries.
    }
  }, []);

  useEffect(() => {
    void refresh();
    const off = onSelectionChanged(() => void refresh());
    const offRegistry = subscribeRegistry(() => void refresh());
    return () => {
      off();
      offRegistry();
    };
  }, [refresh]);

  return selection;
}

function useRecalculate() {
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => () => clearTimeout(timer.current), []);

  const run = useCallback(async () => {
    clearTimeout(timer.current);
    setBusy(true);
    setStatus("Recalculating…");
    try {
      await recalculateWorkbook();
      setStatus("Recalculated.");
      timer.current = setTimeout(() => setStatus(null), RECALC_NOTICE_MS);
    } catch {
      setStatus("Recalculation failed.");
    } finally {
      setBusy(false);
    }
  }, []);

  const reset = useCallback(() => {
    clearTimeout(timer.current);
    setStatus(null);
  }, []);

  return { status, busy, run, reset };
}

/** Focus target after the confirmation view closes: the button that opened it, if it still exists. */
function focusReturnTarget(key: string | null) {
  const target =
    (key && document.querySelector<HTMLElement>(`[data-return-focus="${key}"]`)) ||
    document.getElementById("sources-heading");
  target?.focus();
}

function Signed() {
  const awaiting = useSyncExternalStore(subscribeRegistry, listAwaiting);
  const selection = useSelectedCell();
  const [confirming, setConfirming] = useState<{ id: string; returnTo: string | null } | null>(null);
  const [returnFocus, setReturnFocus] = useState<{ key: string | null } | null>(null);

  useEffect(() => {
    if (confirming || !returnFocus) return;
    focusReturnTarget(returnFocus.key);
    setReturnFocus(null);
  }, [confirming, returnFocus]);

  function openConfirmation(id: string, returnTo: string | null) {
    setConfirming({ id, returnTo });
  }

  if (confirming) {
    const entry = awaiting.find((a) => a.id === confirming.id);
    return (
      <CodeConfirmation
        estimateId={confirming.id}
        question={entry?.question}
        onBack={() => {
          setReturnFocus({ key: confirming.returnTo });
          setConfirming(null);
        }}
      />
    );
  }

  return (
    <>
      {awaiting.length > 0 && (
        <section aria-labelledby="awaiting-heading" className="callout callout-attention awaiting">
          <h2 id="awaiting-heading" tabIndex={-1}>
            Codes to confirm
          </h2>
          <ul role="list" className="awaiting-list">
            {awaiting.map((a) => (
              <li key={a.id} className="awaiting-item">
                <p className="awaiting-question">{a.question}</p>
                {a.address ? <span className="cell-chip">{a.address}</span> : null}
                <button
                  type="button"
                  className="small"
                  data-return-focus={`review-${a.id}`}
                  onClick={() => openConfirmation(a.id, `review-${a.id}`)}
                >
                  Review codes
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <SourcesPane
        estimateId={selection.estimateId}
        address={selection.address}
        onConfirmCodes={(id) => openConfirmation(id, "sources-confirm")}
      />
    </>
  );
}

export function App() {
  const user = useSyncExternalStore(subscribe, getUser);
  const recalc = useRecalculate();
  const { reset: resetRecalc } = recalc;
  const wasSignedIn = useRef(Boolean(user));
  const name = user ? user.display_name || user.email : "";

  // After sign-in the form (and the focused button) is gone: start from the first section heading.
  useEffect(() => {
    if (user && !wasSignedIn.current) document.querySelector<HTMLElement>("main h2")?.focus();
    if (!user) resetRecalc();
    wasSignedIn.current = Boolean(user);
  }, [user, resetRecalc]);

  return (
    <div className="app">
      <header className="appbar">
        <div className="appbar-row">
          <h1 className="brand">
            <img className="brand-mark" src="assets/logomark-192.png" alt="" width={24} height={24} />
            TamSquare
          </h1>
          {user && (
            <button
              type="button"
              className={recalc.busy ? "icon-button is-spinning" : "icon-button"}
              aria-label="Refresh TAM cells"
              title="Refresh TAM cells"
              aria-busy={recalc.busy}
              onClick={() => void recalc.run()}
            >
              <RefreshIcon />
            </button>
          )}
        </div>
        {user && (
          <div className="appbar-account">
            <p className="account-name" title={name}>
              Signed in as <strong>{name}</strong>
            </p>
            <button type="button" className="appbar-button" onClick={() => signOut()}>
              Sign out
            </button>
          </div>
        )}
      </header>
      {user && (
        <p className={recalc.status === "Recalculation failed." ? "status-line is-error" : "status-line"} aria-live="polite">
          {recalc.status}
        </p>
      )}
      <main className="content">{user ? <Signed /> : <SignIn />}</main>
    </div>
  );
}
