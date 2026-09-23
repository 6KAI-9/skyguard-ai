import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AppHeader } from "./AppHeader";

describe("AppHeader", () => {
  it("links every top-level page and marks the current one", () => {
    render(<AppHeader current="/health" />);
    expect(screen.getByRole("link", { name: "Command Centre" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "FaultLab" })).toHaveAttribute("href", "/faultlab");
    const current = screen.getByRole("link", { name: "Sensor Health" });
    expect(current).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Command Centre" })).not.toHaveAttribute("aria-current");
  });

  it("shows the stream's state on every page", () => {
    render(<AppHeader current="/" />);
    expect(screen.getByText(/reconnecting|live/i)).toBeInTheDocument();
  });
});
