import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { getUser, signOut, subscribe } from "../auth/session";
import { getSelectedCell, onSelectionChanged, recalculateWorkbook } from "../office/host";
import { getEstimateForCell, listAwaiting, subscribeRegistry } from "../shared/estimateRegistry";
import { CodeConfirmation } from "./CodeConfirmation";
import { SignIn } from "./SignIn";
import { SourcesPane } from "./SourcesPane";
import { estimateIdFromCell } from "./format";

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

function Signed() {
  const user = useSyncExternalStore(subscribe, getUser);
  const awaiting = useSyncExternalStore(subscribeRegistry, listAwaiting);
  const selection = useSelectedCell();
  const [confirming, setConfirming] = useState<string | null>(null);
  const [recalcStatus, setRecalcStatus] = useState<string | null>(null);

  if (confirming) {
    const entry = awaiting.find((a) => a.id === confirming);
    return <CodeConfirmation estimateId={confirming} question={entry?.question} onBack={() => setConfirming(null)} />;
  }

  return (
    <>
      <div className="row account">
        <span>
          Signed in as <strong>{user?.display_name || user?.email}</strong>
        </span>
        <button type="button" className="link-button" onClick={() => signOut()}>
          Sign out
        </button>
      </div>

      {awaiting.length > 0 && (
        <section aria-labelledby="awaiting-heading" className="card attention">
          <h2 id="awaiting-heading">Codes to confirm</h2>
          <ul>
            {awaiting.map((a) => (
              <li key={a.id} className="row">
                <span>
                  {a.question}
                  {a.address ? <span className="muted"> ({a.address})</span> : null}
                </span>
                <button type="button" className="primary" onClick={() => setConfirming(a.id)}>
                  Review codes
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <SourcesPane estimateId={selection.estimateId} address={selection.address} onConfirmCodes={setConfirming} />

      <section aria-labelledby="tools-heading" className="card">
        <h2 id="tools-heading">Workbook</h2>
        <button
          type="button"
          onClick={async () => {
            setRecalcStatus("Recalculating…");
            try {
              await recalculateWorkbook();
              setRecalcStatus("Recalculated.");
            } catch {
              setRecalcStatus("Recalculation failed.");
            }
          }}
        >
          Refresh TAM cells
        </button>
        <p className="muted" aria-live="polite">
          {recalcStatus}
        </p>
      </section>
    </>
  );
}

export function App() {
  const user = useSyncExternalStore(subscribe, getUser);
  return (
    <main>
      <header>
        <h1>TamSquare</h1>
      </header>
      {user ? <Signed /> : <SignIn />}
    </main>
  );
}
