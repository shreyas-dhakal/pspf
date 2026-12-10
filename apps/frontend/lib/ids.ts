/** Parse a comma/space/newline separated list of UUIDs. Returns the ids and any tokens that are not UUIDs. */
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function parseIds(text: string): { ids: string[]; invalid: string[] } {
  const tokens = text.split(/[\s,;]+/).map((t) => t.trim()).filter(Boolean);
  return { ids: tokens.filter((t) => UUID_RE.test(t)), invalid: tokens.filter((t) => !UUID_RE.test(t)) };
}
export const isUuid = (v: string) => UUID_RE.test(v.trim());
