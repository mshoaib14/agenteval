/** "a, b" or one item per line, to a list without blanks or repeats. */
export const splitList = (text: string) => [
  ...new Set(
    text
      .split(/[,\n]/)
      .map((item) => item.trim())
      .filter(Boolean),
  ),
];

/** One item per line. Unlike splitList, commas stay part of the item. */
export const splitLines = (text: string) =>
  text
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean);

export const joinList = (items: string[] | null | undefined) => (items ?? []).join(", ");
export const joinLines = (items: string[] | null | undefined) => (items ?? []).join("\n");

export type Parsed<T> = { ok: true; value: T } | { ok: false; error: string };

export function parseJson<T>(text: string, kind: "object" | "array"): Parsed<T> {
  try {
    const value: unknown = JSON.parse(text);
    const matches =
      kind === "array"
        ? Array.isArray(value)
        : value !== null && typeof value === "object" && !Array.isArray(value);
    return matches ? { ok: true, value: value as T } : { ok: false, error: `Expected a JSON ${kind}.` };
  } catch (error) {
    return { ok: false, error: `Not valid JSON: ${(error as Error).message}` };
  }
}

export const toJson = (value: unknown) => JSON.stringify(value, null, 2);
