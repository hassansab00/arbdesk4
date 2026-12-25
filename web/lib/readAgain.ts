// A page's read that fails is tried once more, and the reason is logged. On 25 Dec /api/all-city-no failed twice, both
// times on the first read after a quiet spell, and answered the next read; the route had dropped the database's
// message, so the cause could not be seen. Reads only. A second failure is still a 503: nothing is substituted.
export const RETRY_MS = 400;
type Failed = { code?: string; message?: string } | null | undefined;

export class ReadFailed extends Error {}

/** Throws ReadFailed with the first failed read's own code and message; `what` names the reads in order. */
export function check(reads: Record<string, { error: unknown }>): void {
  for (const [what, r] of Object.entries(reads)) if (r.error) {
    const e = r.error as Failed;
    throw new ReadFailed(`${what}: ${[e?.code, e?.message].filter(Boolean).join(' ') || 'unknown error'}`);
  }
}

export async function readAgain<T>(page: string, read: () => Promise<T>, wait = RETRY_MS): Promise<T> {
  try { return await read(); }
  catch (first) {
    console.error(`${page}: read failed, trying once more: ${first instanceof Error ? first.message : String(first)}`);
    await new Promise(r => setTimeout(r, wait));
    try { const out = await read(); console.warn(`${page}: the second read worked`); return out; }
    catch (second) { console.error(`${page}: the second read failed too: ${second instanceof Error ? second.message : String(second)}`); throw second; }
  }
}
