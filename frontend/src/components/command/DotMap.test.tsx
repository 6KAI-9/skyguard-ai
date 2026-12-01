/**
 * The hero map. Asserted: every station is reachable and named with its state
 * in words, selection is visible and keyboard-operable, only critical pulses,
 * India stays credited (ADR-0087), and the hover card never invents a reading.
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { station, verdict } from "@/lib/testing/fixtures";
import { DotMap } from "./DotMap";

const stations = [
  station({ id: "AWS-001", name: "New Delhi / Palam", latitude: 28.56, longitude: 77.11, status: "NORMAL" }),
  station({ id: "AWS-004", name: "Calcutta / Dum Dum", latitude: 22.65, longitude: 88.45, status: "CRITICAL" }),
  station({ id: "AWS-009", name: "Ahmadabad", latitude: 23.07, longitude: 72.63, status: null, health: null, trust: null }),
];
const latest = { "AWS-004": verdict({ station_id: "AWS-004", observed: { temperature: 32.2, pressure: 1014.9, humidity: 88 } }) };

const renderMap = (onSelect = vi.fn()) =>
  render(<DotMap stations={stations} latest={latest} selected="AWS-004" onSelect={onSelect} />);

describe("DotMap", () => {
  it("names every station with its state in words", () => {
    renderMap();
    expect(screen.getByRole("button", { name: "AWS-001 New Delhi / Palam, normal" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "AWS-004 Calcutta / Dum Dum, critical" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "AWS-009 Ahmadabad, never assessed" })).toBeInTheDocument();
  });

  it("selects a station by click and by keyboard", () => {
    const onSelect = vi.fn();
    renderMap(onSelect);
    fireEvent.click(screen.getByRole("button", { name: /AWS-001/ }));
    fireEvent.keyDown(screen.getByRole("button", { name: /AWS-009/ }), { key: "Enter" });
    expect(onSelect.mock.calls).toEqual([["AWS-001"], ["AWS-009"]]);
  });

  it("frames the selected station and only that one", () => {
    const { container } = renderMap();
    expect(container.querySelectorAll("[data-selection-frame]")).toHaveLength(1);
    expect(screen.getByRole("button", { name: /AWS-004/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /AWS-001/ })).toHaveAttribute("aria-pressed", "false");
  });

  it("pulses only a critical station", () => {
    renderMap();
    expect(screen.getByRole("button", { name: /AWS-004/ }).querySelector(".sg-pulse")).not.toBeNull();
    expect(screen.getByRole("button", { name: /AWS-001/ }).querySelector(".sg-pulse")).toBeNull();
  });

  it("keeps India's outline and its credit", () => {
    const { container } = renderMap();
    expect(container.querySelectorAll("path[data-outline]")).toHaveLength(1);
    expect(screen.getByText(/Boundary: Natural Earth, India point-of-view/)).toBeInTheDocument();
  });

  it("shows a hovered station's latest reading, and never-assessed rather than a default", () => {
    renderMap();
    fireEvent.pointerEnter(screen.getByRole("button", { name: /AWS-004/ }));
    const card = screen.getByRole("tooltip");
    expect(within(card).getByText("32.2 °C")).toBeInTheDocument();
    fireEvent.pointerLeave(screen.getByRole("button", { name: /AWS-004/ }));
    fireEvent.pointerEnter(screen.getByRole("button", { name: /AWS-009/ }));
    const empty = screen.getByRole("tooltip");
    expect(within(empty).getAllByText("never assessed").length).toBeGreaterThan(0);
    expect(within(empty).queryByText(/°C/)).toBeNull();
  });
});

describe("DotMap hit area", () => {
  it("covers the gap between a station's orb and its label", () => {
    render(<DotMap stations={stations} latest={latest} selected="AWS-004" onSelect={vi.fn()} />);
    const button = screen.getByRole("button", { name: /AWS-004/ });
    const hit = button.querySelector("rect[fill='transparent']");
    expect(hit).not.toBeNull();
    expect(Number(hit?.getAttribute("width"))).toBeGreaterThan(80);
  });
});
