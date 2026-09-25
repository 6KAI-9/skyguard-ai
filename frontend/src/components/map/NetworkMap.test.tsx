/**
 * The map's promises, asserted where a person would notice them breaking:
 * every station is reachable and named with its state, an unassessed station is
 * never presented as healthy, and no border is drawn that we cannot vouch for.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { NetworkMap } from "./NetworkMap";

const station = (id: string, status: string | null, lon = 77, lat = 28) =>
  ({ id, name: `${id} name`, latitude: lat, longitude: lon, elevation_m: 0, status }) as never;

describe("NetworkMap", () => {
  it("draws one marker per station, named with its state", () => {
    render(
      <NetworkMap
        stations={[station("AWS-001", "CRITICAL"), station("AWS-002", "NORMAL", 72.9, 19.1)]}
      />,
    );
    expect(screen.getByRole("link", { name: /AWS-001.*critical/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /AWS-002.*normal/i })).toBeInTheDocument();
  });

  it("names an unassessed station as never assessed, not normal", () => {
    render(<NetworkMap stations={[station("AWS-003", null)]} />);
    const marker = screen.getByRole("link", { name: /AWS-003.*never assessed/i });
    expect(marker).toBeInTheDocument();
    expect(marker.getAttribute("aria-label")).not.toMatch(/normal/i);
  });

  it("links each marker to its station's page", () => {
    render(<NetworkMap stations={[station("AWS-007", "WATCH", 76.9, 8.5)]} />);
    expect(screen.getByRole("link", { name: /AWS-007/ })).toHaveAttribute("href", "/stations/AWS-007");
  });

  it("draws one catchment cell per station", () => {
    const { container } = render(
      <NetworkMap
        stations={[station("A", "NORMAL"), station("B", "WATCH", 88, 22), station("C", null, 76, 9)]}
      />,
    );
    expect(container.querySelectorAll("[data-cell]")).toHaveLength(3);
  });

  it("leaves an unassessed station's cell untinted", () => {
    const { container } = render(
      <NetworkMap stations={[station("A", "CRITICAL"), station("B", null, 88, 22)]} />,
    );
    const cell = container.querySelector('[data-cell="B"]');
    expect(cell).toHaveAttribute("fill", "none");
  });

  it("tells watch from suspicious by ring shape, not colour alone", () => {
    // Under deuteranopia these two inks come out close (accessibility review, ADR-0081).
    const { container } = render(
      <NetworkMap stations={[station("W", "WATCH"), station("S", "SUSPICIOUS", 88, 22)]} />,
    );
    const ring = (id: string) => container.querySelector(`[data-ring="${id}"]`);
    expect(ring("W")).toHaveAttribute("stroke-dasharray");
    expect(ring("S")).not.toHaveAttribute("stroke-dasharray");
  });

  it("puts a label on the left when a neighbour sits just to its right", () => {
    // Bangalore and Madras: the same latitude, 2.5 degrees apart.
    const { container } = render(
      <NetworkMap
        stations={[station("AWS-005", null, 77.67, 12.95), station("AWS-003", null, 80.17, 12.99)]}
      />,
    );
    const label = (id: string) =>
      [...container.querySelectorAll("text")].find((t) => t.textContent === id)!;
    expect(label("AWS-005")).toHaveAttribute("text-anchor", "end");
    expect(label("AWS-003")).toHaveAttribute("text-anchor", "start");
  });

  it("draws India's outline from the vendored boundary, and no other border", () => {
    // ADR-0087: the India point-of-view edition, checksummed by test_geo_manifest.py.
    const { container } = render(<NetworkMap stations={[]} />);
    const outlines = container.querySelectorAll("[data-outline]");
    expect(outlines).toHaveLength(1);
    expect(outlines[0].getAttribute("d")).toMatch(/^M/);
  });

  it("keeps each catchment cell inside the national outline", () => {
    const { container } = render(<NetworkMap stations={[station("A", "NORMAL")]} />);
    const cells = container.querySelector("[data-cell]")!.parentElement!;
    expect(cells.getAttribute("clip-path")).toBe("url(#sg-india)");
    expect(container.querySelector("clipPath#sg-india path")).not.toBeNull();
  });

  it("credits the boundary's source", () => {
    render(<NetworkMap stations={[]} />);
    expect(screen.getByText(/Natural Earth.*India point-of-view/i)).toBeInTheDocument();
  });
});
