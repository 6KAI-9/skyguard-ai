/**
 * ADR-0060's rule, as a test rather than a convention.
 *
 * P7 spent most of itself stopping the API inventing answers: a station nothing
 * has assessed reports null status, health and trust. The last place that
 * discipline can be lost is the renderer, so it is asserted here.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Figure, StateDot } from "./Figure";

describe("Figure", () => {
  it("renders a number with its unit", () => {
    render(<Figure value={41} unit="trust" />);
    expect(screen.getByText("41")).toBeInTheDocument();
  });

  it("renders null as 'never assessed', not as zero", () => {
    render(<Figure value={null} unit="trust" />);
    expect(screen.getByText(/never assessed/i)).toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });

  it("marks a null figure up as unavailable for assistive technology", () => {
    render(<Figure value={null} />);
    expect(screen.getByRole("status")).toHaveAttribute("data-assessed", "false");
  });

  it("renders zero as zero, because zero is a measurement", () => {
    render(<Figure value={0} unit="trust" />);
    expect(screen.getByText("0")).toBeInTheDocument();
    expect(screen.queryByText(/never assessed/i)).not.toBeInTheDocument();
  });
});

describe("StateDot", () => {
  it("carries a text label beside colour, so colour is not the only channel", () => {
    render(<StateDot state="critical" />);
    expect(screen.getByText(/critical/i)).toBeInTheDocument();
  });

  it("renders an unassessed station distinctly from a healthy one", () => {
    const { container: unknown } = render(<StateDot state={null} />);
    const { container: healthy } = render(<StateDot state="normal" />);
    expect(unknown.innerHTML).not.toEqual(healthy.innerHTML);
  });
});
