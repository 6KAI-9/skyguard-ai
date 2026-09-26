/**
 * An evidence row is a claim that a channel looked at this reading. Channel F
 * (ERA5, ADR-0088) is built but unenabled (ADR-0089): its row must not appear
 * unless it actually took part, or the page says an ERA5 check ran when none did.
 */
import { describe, expect, it } from "vitest";
import { shownChannels } from "./channels";

const five = ["statistical", "isolation", "temporal", "coherence", "persistence"];

describe("shownChannels", () => {
  it("shows the five core channels and hides reanalysis when it took no part", () => {
    const shown = shownChannels([
      { channel: "coherence", weight: 0.6 },
      { channel: "temporal", weight: 0.4 },
    ]);
    expect(shown).toEqual(five);
  });

  it("shows reanalysis when it contributed to the verdict", () => {
    const shown = shownChannels([
      { channel: "reanalysis", weight: 0.7 },
      { channel: "coherence", weight: 0.3 },
    ]);
    expect(shown).toEqual([...five, "reanalysis"]);
  });

  it("still shows the core five when the decomposition is absent", () => {
    expect(shownChannels(undefined)).toEqual(five);
  });
});
