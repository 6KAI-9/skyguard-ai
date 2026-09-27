/**
 * A marker's type and hit target are sized in screen pixels, whatever the map's
 * scale. The map draws in an 800 x 900 viewBox that the browser shrinks to fit
 * its panel; a size written in viewBox units shrinks with it, which put station
 * labels near 7px and the click target near 6px on the Command Centre.
 */
import { cleanup, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StationMarker } from "./StationMarker";

function drawn(renderScale: number, zoom = 1) {
  render(
    <svg>
      <StationMarker
        id="AWS-001"
        name="New Delhi / Palam"
        state="normal"
        x={100}
        y={100}
        zoom={zoom}
        renderScale={renderScale}
        reducedMotion
      />
    </svg>,
  );
  return screen.getByText("AWS-001");
}

describe("StationMarker", () => {
  it("keeps its label the same on-screen size when the map renders at half scale", () => {
    const full = Number(drawn(1).getAttribute("font-size"));
    cleanup();
    const half = Number(drawn(0.5).getAttribute("font-size"));
    // Twice the viewBox units at half scale is the same number of pixels.
    expect(half).toBeCloseTo(full * 2);
  });

  it("composes the render scale with the camera zoom", () => {
    const label = drawn(0.5, 2);
    expect(Number(label.getAttribute("font-size"))).toBeCloseTo(13 / (0.5 * 2));
  });
});
