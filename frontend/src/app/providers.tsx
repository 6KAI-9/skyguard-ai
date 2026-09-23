"use client";

/**
 * The one place the socket is opened and its frames are routed.
 *
 * Each frame goes to the live store (the capped telemetry window, the gap
 * count) and to the query cache (the alert list a fetch filled), so a page
 * reading either never needs to know whether a value was fetched or streamed.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiBaseUrl } from "@/lib/api/client";
import { applyFrame } from "@/lib/live/patch";
import { createStationRefresher } from "@/lib/live/refresh";
import { connectLive } from "@/lib/live/socket";
import { useLiveStore } from "@/lib/live/store";

export function Providers({ children }: { children: React.ReactNode }) {
  // Created once per mount; its identity is stable, so the effect below does
  // not reconnect on re-render.
  const [client] = useState(() => new QueryClient());
  const ingest = useLiveStore((s) => s.ingest);
  const setConnected = useLiveStore((s) => s.setConnected);

  useEffect(() => {
    const url = `${apiBaseUrl.replace(/^http/, "ws")}/api/v1/ws/live`;
    const stations = createStationRefresher(client);
    const disconnect = connectLive(
      url,
      (frame) => {
        ingest(frame);
        applyFrame(client, frame);
        stations.onFrame(frame);
      },
      () => setConnected(true),
      () => setConnected(false),
    );
    return () => {
      disconnect();
      stations.dispose();
    };
  }, [client, ingest, setConnected]);

  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
