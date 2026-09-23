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

/**
 * The body is surfaced rather than swallowed: the backend's refusals carry the
 * reason, and hiding it would turn a considered refusal into a blank failure.
 * FastAPI puts that reason in `detail`; anything else is shown as sent.
 */
async function refusal(response: Response, path: string): Promise<ApiError> {
  const text = await response.text().catch(() => "");
  let message = text || response.statusText;
  try {
    const parsed: unknown = JSON.parse(text);
    if (parsed && typeof parsed === "object" && "detail" in parsed) {
      const detail = (parsed as { detail: unknown }).detail;
      message = typeof detail === "string" ? detail : JSON.stringify(detail);
    }
  } catch {
    // Not JSON: the text itself is the message.
  }
  return new ApiError(response.status, path, message);
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, { signal });
  if (!response.ok) throw await refusal(response, path);
  return (await response.json()) as T;
}

export async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await refusal(response, path);
  return (await response.json()) as T;
}
