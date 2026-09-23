import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, getJson, postJson } from "./client";

afterEach(() => vi.unstubAllGlobals());

const respond = (status: number, body: unknown) =>
  vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));

describe("postJson", () => {
  it("sends the body as JSON and returns the parsed reply", async () => {
    const fetchMock = respond(202, { injection_id: "INJ-1" });
    vi.stubGlobal("fetch", fetchMock);
    const reply = await postJson<{ injection_id: string }>("/api/v1/faultlab/inject", { a: 1 });
    expect(reply.injection_id).toBe("INJ-1");
    const [, init] = fetchMock.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ a: 1 });
  });

  it("surfaces the backend's refusal as the error message, not the raw body", async () => {
    vi.stubGlobal("fetch", respond(409, { detail: "No stream is running for AWS-004." }));
    const error = await postJson("/api/v1/faultlab/inject", {}).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(409);
    expect((error as ApiError).message).toBe("No stream is running for AWS-004.");
  });
});

describe("getJson", () => {
  it("reads FastAPI's detail the same way", async () => {
    vi.stubGlobal("fetch", respond(404, { detail: "Unknown station AWS-099." }));
    const error = await getJson("/api/v1/stations/AWS-099").catch((e: unknown) => e);
    expect((error as ApiError).message).toBe("Unknown station AWS-099.");
  });

  it("falls back to the text when the refusal is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("gateway down", { status: 502 })));
    const error = await getJson("/x").catch((e: unknown) => e);
    expect((error as ApiError).message).toBe("gateway down");
  });
});
