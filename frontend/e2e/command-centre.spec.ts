/**
 * The Command Centre against a live, streaming backend.
 *
 * What a judge would see in the first ten seconds: nine stations, the socket
 * live, the streamed station assessed by the real pipeline, and the eight that
 * nothing has streamed saying so rather than claiming health.
 */
import { expect, test } from "@playwright/test";

test("the Command Centre shows the live network", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /skip intro/i }).click();

  const stationRows = page.getByRole("row", { name: /AWS-00\d/ });
  await expect(stationRows).toHaveCount(9, { timeout: 15_000 });

  await expect(page.getByText("Live", { exact: true })).toBeVisible({ timeout: 15_000 });

  // AWS-001 is the station the simulator streams (spec section 8); the pipeline
  // scores it within the smoke window, so its row leaves "never assessed".
  const streamed = page.getByRole("row", { name: /AWS-001/ });
  await expect(streamed).not.toContainText(/never assessed/i, { timeout: 30_000 });

  // A station nothing has streamed must say so, never render a default.
  await expect(page.getByRole("row", { name: /AWS-008/ })).toContainText(/never assessed/i);

  await expect(page.getByRole("link", { name: /AWS-001 New Delhi/ })).toBeVisible();
  await expect(page.getByText(/national outline is withheld/i)).toBeVisible();
});
