/**
 * The single place a URL is built. Everything else takes typed data.
 *
 * `NEXT_PUBLIC_API_BASE_URL` names the published host port rather than the
 * compose service, because the browser resolves it — `http://backend:8000`
 * resolves inside the compose network and nowhere else (docker-compose.yml).
 */
import type { components } from "@/lib/api/generated";

export type Schemas = components["schemas"];
export type StationSummary = Schemas["StationSummary"];
export type AlertSummary = Schemas["AlertSummary"];
export type InferenceVerdict = Schemas["InferenceVerdict"];

export const apiBaseUrl =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly path: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, { signal });
  if (!response.ok) {
    // The body is surfaced rather than swallowed: the backend's refusals carry
    // the reason a reading was rejected, and hiding it here would turn a
    // considered refusal into a blank failure.
    const detail = await response.text().catch(() => "");
    throw new ApiError(response.status, path, detail || response.statusText);
  }
  return (await response.json()) as T;
}
