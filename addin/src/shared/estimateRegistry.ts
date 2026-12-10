// In-memory registry shared (via the shared runtime) between the custom functions and the task
// pane: which estimate each TAM.ESTIMATE cell created, and which estimates await code confirmation.
// Holds only ids and question text; nothing here is persisted.

export interface AwaitingEstimate {
  id: string;
  question: string;
  address: string | null;
}

type Listener = () => void;

const keyToEstimate = new Map<string, string>();
const cellToEstimate = new Map<string, string>();
const awaiting = new Map<string, AwaitingEstimate>();
const listeners = new Set<Listener>();
// Stable array reference between changes, so React's useSyncExternalStore can use listAwaiting.
let awaitingList: AwaitingEstimate[] = [];

function notify(): void {
  awaitingList = Array.from(awaiting.values());
  for (const listener of Array.from(listeners)) {
    try {
      listener();
    } catch {
      // ignore
    }
  }
}

/** "'My Sheet'!$B$2" and "My Sheet!B2" both become "MY SHEET!B2". */
export function normalizeAddress(address: string): string {
  const bang = address.lastIndexOf("!");
  let sheet = bang >= 0 ? address.slice(0, bang) : "";
  const cell = (bang >= 0 ? address.slice(bang + 1) : address).replace(/\$/g, "").split(":")[0];
  if (sheet.startsWith("'") && sheet.endsWith("'")) sheet = sheet.slice(1, -1).replace(/''/g, "'");
  return `${sheet}!${cell}`.toUpperCase();
}

export function getEstimateForKey(key: string): string | undefined {
  return keyToEstimate.get(key);
}

export function rememberEstimate(key: string, estimateId: string, address: string | null): void {
  keyToEstimate.set(key, estimateId);
  if (address) cellToEstimate.set(normalizeAddress(address), estimateId);
  notify();
}

export function getEstimateForCell(address: string): string | undefined {
  return cellToEstimate.get(normalizeAddress(address));
}

export function markAwaiting(entry: AwaitingEstimate): boolean {
  const isNew = !awaiting.has(entry.id);
  awaiting.set(entry.id, entry);
  if (isNew) notify();
  return isNew;
}

export function clearAwaiting(estimateId: string): void {
  if (awaiting.delete(estimateId)) notify();
}

export function listAwaiting(): AwaitingEstimate[] {
  return awaitingList;
}

export function subscribeRegistry(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Test helper. */
export function resetRegistry(): void {
  keyToEstimate.clear();
  cellToEstimate.clear();
  awaiting.clear();
  notify();
}
