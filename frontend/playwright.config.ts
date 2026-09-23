/**
 * The Playwright smoke: P7's transferred gate, run against a live backend
 * (ROADMAP section 17.2; P8's first checkbox in docs/STATE.md).
 *
 * Playwright starts both halves itself. The backend is `scripts/smoke_stack.py` —
 * a fresh, migrated, seeded SQLite database with the stream simulator on — and
 * the frontend is the production build. `SMOKE_WITHOUT_BACKEND=1` leaves the
 * backend out, which is how the smoke is proved able to fail.
 */
import { defineConfig } from "@playwright/test";

const backend = {
  command: "uv run python ../scripts/smoke_stack.py",
  url: "http://127.0.0.1:8000/health",
  timeout: 120_000,
  reuseExistingServer: false,
};

const frontend = {
  command: "npx next start -p 3000",
  url: "http://127.0.0.1:3000",
  timeout: 60_000,
  reuseExistingServer: false,
};

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  retries: 0,
  reporter: "list",
  timeout: 60_000,
  use: { baseURL: "http://localhost:3000" },
  webServer: process.env.SMOKE_WITHOUT_BACKEND ? [frontend] : [backend, frontend],
});
