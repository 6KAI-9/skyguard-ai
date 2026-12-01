import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { station } from "@/lib/testing/fixtures";
import { useSelection } from "@/lib/state/selection";
import { Sidebar } from "./Sidebar";

const stations = [station({ id: "AWS-001", name: "New Delhi / Palam" }), station({ id: "AWS-004", name: "Calcutta / Dum Dum" })];

describe("Sidebar", () => {
  beforeEach(() => useSelection.setState({ stationId: null }));

  it("marks the current page", () => {
    render(<Sidebar current="/" stations={stations} selected="AWS-004" />);
    expect(screen.getByRole("link", { name: "Command Centre" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Sensor health" })).not.toHaveAttribute("aria-current");
  });

  it("lists only destinations that exist (ADR-0092 rule 8)", () => {
    render(<Sidebar current="/" stations={stations} selected="AWS-004" />);
    const nav = screen.getByRole("navigation", { name: "Pages" });
    expect(within(nav).queryByText("Alerts")).toBeNull();
    expect(within(nav).queryByText("Evidence")).toBeNull();
    expect(screen.getByRole("link", { name: /inject a fault/i })).toHaveAttribute("href", "/faultlab");
  });

  it("lists every station by id and city, the selected one marked", () => {
    render(<Sidebar current="/" stations={stations} selected="AWS-004" />);
    const tree = screen.getByRole("list", { name: "Stations" });
    expect(within(tree).getByRole("link", { name: "AWS-001 New Delhi" })).toBeInTheDocument();
    expect(within(tree).getByRole("link", { name: "AWS-004 Calcutta" })).toHaveAttribute("aria-current", "true");
  });

  it("selects a station from the tree", () => {
    render(<Sidebar current="/" stations={stations} selected="AWS-004" />);
    fireEvent.click(screen.getByRole("link", { name: "AWS-001 New Delhi" }));
    expect(useSelection.getState().stationId).toBe("AWS-001");
  });
});
