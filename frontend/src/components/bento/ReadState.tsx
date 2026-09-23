/**
 * What a panel shows while its read is in flight, and when it failed.
 *
 * A refusal (4xx) is the backend's considered answer and is shown as written —
 * "Unknown station AWS-099." is the whole story. Anything else means the
 * backend could not be reached, and the query is retrying. Neither is ever
 * rendered as an empty list, which would state something false.
 */
import { ApiError } from "@/lib/api/client";

export function Failure({ error }: { error: Error }) {
  const refused = error instanceof ApiError && error.status >= 400 && error.status < 500;
  return (
    <div className="px-5 pb-5" role="alert">
      {refused ? (
        <p className="text-sm text-text">{error.message}</p>
      ) : (
        <>
          <p className="text-sm text-text">Backend unreachable — retrying.</p>
          <p className="mt-1 text-xs text-muted">{error.message}</p>
        </>
      )}
    </div>
  );
}

export function Loading({ what }: { what: string }) {
  return <p className="px-5 pb-5 text-sm text-muted">Loading {what}…</p>;
}
