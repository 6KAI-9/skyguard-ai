/**
 * One store for everything the socket says.
 *
 * The sequence number is per subscription and the backend numbers frames BEFORE
 * dropping the oldest, so a gap is the server telling this client it fell
 * behind. It is counted and surfaced, never interpolated across: smoothing it
 * here would re-introduce in the UI exactly what the backend refuses to do.
 */
import { create } from "zustand";
import { createRingBuffer } from "./buffer";
import type { AlertSummary, InferenceVerdict } from "@/lib/api/client";

/** Frames held per stream. A cap, not a measurement (ROADMAP section 15.3). */
export const VERDICT_CAPACITY = 500;
export const ALERT_CAPACITY = 200;

/**
 * Mirrors `backend/app/schemas/live.py`'s `LiveFrame` by hand, because a
 * WebSocket message is not part of the OpenAPI document the rest of the client
 * is generated from. `test_live_frame_mirror.py` fails when the two drift.
 */
export type LiveFrame = {
  kind: "verdict" | "alert" | "heartbeat";
  sequence: number;
  verdict?: InferenceVerdict | null;
  alert?: AlertSummary | null;
};

type LiveState = {
  connected: boolean;
  lastSequence: number | null;
  gaps: number;
  verdicts: readonly InferenceVerdict[];
  alerts: readonly AlertSummary[];
  ingest: (frame: LiveFrame) => void;
  setConnected: (value: boolean) => void;
  reset: () => void;
};

const verdictBuffer = createRingBuffer<InferenceVerdict>(VERDICT_CAPACITY);
const alertBuffer = createRingBuffer<AlertSummary>(ALERT_CAPACITY);

export const useLiveStore = create<LiveState>((set, get) => ({
  connected: false,
  lastSequence: null,
  gaps: 0,
  verdicts: [],
  alerts: [],

  ingest(frame) {
    const previous = get().lastSequence;
    // A gap is only meaningful against a previous frame on the same connection.
    const missed = previous !== null && frame.sequence > previous + 1;

    if (frame.kind === "verdict" && frame.verdict) verdictBuffer.push(frame.verdict);
    if (frame.kind === "alert" && frame.alert) alertBuffer.push(frame.alert);

    set({
      lastSequence: frame.sequence,
      gaps: get().gaps + (missed ? 1 : 0),
      verdicts: verdictBuffer.items(),
      alerts: alertBuffer.items(),
    });
  },

  setConnected(value) {
    // A new connection restarts the numbering, so the previous sequence must
    // not survive it — otherwise the first frame after a reconnect reads as a
    // gap of thousands.
    set(value ? { connected: true, lastSequence: null } : { connected: false });
  },

  reset() {
    verdictBuffer.clear();
    alertBuffer.clear();
    set({ connected: false, lastSequence: null, gaps: 0, verdicts: [], alerts: [] });
  },
}));
