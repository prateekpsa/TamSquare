// Idempotency-Key for TAM.ESTIMATE (docs/api_contracts.md §1: a UUID, repeats within 24 h return
// the original response). The key is a hash of a per-session random salt, the calling cell and the
// normalised request, so recalculating the same cell never creates a second estimate, while a new
// session (or a different cell) deliberately starts a fresh one.

let sessionSalt: string | null = null;

function toHex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function getSessionSalt(): string {
  if (!sessionSalt) {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    sessionSalt = toHex(bytes);
  }
  return sessionSalt;
}

/** Test helper: forget the salt so the next call draws a new one (simulates a new session). */
export function resetSessionSalt(): void {
  sessionSalt = null;
}

export function normalizeQuestion(question: string): string {
  return question.trim().replace(/\s+/g, " ");
}

/** SHA-256 of the parts, laid out as an RFC 4122 UUID string (version nibble 4, variant 10). */
export async function deriveIdempotencyKey(parts: {
  question: string;
  address: string | null;
}): Promise<string> {
  const material = [getSessionSalt(), parts.address ?? "", normalizeQuestion(parts.question).toLowerCase()].join(
    "\u001f",
  );
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(material)));
  const b = digest.slice(0, 16);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const hex = toHex(b);
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
