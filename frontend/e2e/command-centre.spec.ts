/**
 * The Command Centre against a live, streaming backend (ADR-0093 layout).
 *
 * What a judge would see in the first ten seconds: nine stations on the map,
 * the stream live, every station assessed by the real pipeline (ADR-0090), and
 * the inspector following the station the operator picks.
 */
import { expect, test } from "@playwright/test";

test("the Command Centre shows the live network", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /skip intro/i }).click();

  const stations = page.getByRole("button", { name: /^AWS-00\d / });
  await expect(stations).toHaveCount(9, { timeout: 15_000 });
  await expect(page.getByText(/· Live, /)).toBeVisible({ timeout: 15_000 });

  // The simulator streams the whole network (ADR-0090), so every station is
  // scored by the real pipeline within the smoke window and none is left
  // reading "never assessed" — not one station out of nine.
  for (let n = 1; n <= 9; n++) {
    const marker = page.getByRole("button", { name: new RegExp(`^AWS-00${n} `) });
    await expect(marker).not.toHaveAccessibleName(/never assessed/i, { timeout: 60_000 });
  }

  // ADR-0087: India's outline is drawn, and its source credited on the map.
  await expect(page.locator("path[data-outline]")).toHaveCount(1);
  await expect(page.getByText(/Boundary: Natural Earth, India point-of-view/)).toBeVisible();

  // Picking a station on the map moves the inspector and the verdict strip to it.
  await page.getByRole("button", { name: /^AWS-004 / }).click();
  const inspector = page.getByRole("region", { name: "Selected station" });
  await expect(inspector).toContainText("AWS-004 ·");
  await expect(page.getByRole("region", { name: "Latest verdict" })).toContainText("AWS-004 · live");

  // "Open station" navigates in-app: a full reload would drop the live store,
  // the socket and the query cache (code review, P8). The window mark survives
  // only a client-side navigation.
  await page.evaluate(() => ((window as unknown as { __sgMark: number }).__sgMark = 1));
  await page.getByRole("link", { name: /open station/i }).click();
  await expect(page).toHaveURL(/\/stations\/AWS-004$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("AWS-004");
  expect(await page.evaluate(() => (window as unknown as { __sgMark?: number }).__sgMark)).toBe(1);
});
