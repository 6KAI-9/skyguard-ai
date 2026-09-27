/**
 * The Command Centre against a live, streaming backend.
 *
 * What a judge would see in the first ten seconds: nine stations, the socket
 * live, and every one of them assessed by the real pipeline (ADR-0090).
 */
import { expect, test } from "@playwright/test";

test("the Command Centre shows the live network", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /skip intro/i }).click();

  const stationRows = page.getByRole("row", { name: /AWS-00\d/ });
  await expect(stationRows).toHaveCount(9, { timeout: 15_000 });

  await expect(page.getByText("Live", { exact: true })).toBeVisible({ timeout: 15_000 });

  // The simulator streams the whole network (ADR-0090), so every station is
  // scored by the real pipeline within the smoke window and none is left
  // reading "never assessed" — not one station out of nine.
  for (let n = 1; n <= 9; n++) {
    const row = page.getByRole("row", { name: new RegExp(`AWS-00${n}`) });
    await expect(row).not.toContainText(/never assessed/i, { timeout: 60_000 });
  }

  await expect(page.getByRole("link", { name: /AWS-001 New Delhi/ })).toBeVisible();
  // ADR-0087: India's outline is drawn, and its source credited on the map.
  await expect(page.locator("path[data-outline]")).toHaveCount(1);
  await expect(page.getByText(/Boundary: Natural Earth, India point-of-view/)).toBeVisible();

  // A map marker navigates in-app: a full reload would drop the live store,
  // the socket and the query cache (code review, P8). The window mark survives
  // only a client-side navigation.
  await page.evaluate(() => ((window as unknown as { __sgMark: number }).__sgMark = 1));
  await page.getByRole("link", { name: /AWS-001 New Delhi/ }).click();
  await expect(page).toHaveURL(/\/stations\/AWS-001$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("AWS-001");
  expect(await page.evaluate(() => (window as unknown as { __sgMark?: number }).__sgMark)).toBe(1);
});
