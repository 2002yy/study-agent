import { expect, it } from "vitest";
import { requestUuid } from "./requestUuid";

it("retains UUID v4 format and independent operation IDs without randomUUID", () => {
  const source = { getRandomValues: crypto.getRandomValues.bind(crypto) };
  const ids = Array.from({length:16}, () => requestUuid(source));
  expect(new Set(ids).size).toBe(ids.length);
  for (const id of ids) expect(id).toMatch(/^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/);
});
