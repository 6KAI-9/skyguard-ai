/**
 * One socket, one reconnect policy.
 *
 * Returns its own teardown so a React effect can call it directly. Reconnect
 * backs off rather than hammering a backend that is down, and every reconnect
 * resets the sequence baseline because numbering is per connection.
 */
import type { LiveFrame } from "./store";

/** Backoff bounds. Chosen values, not measurements. */
const FIRST_RETRY_MS = 500;
const MAX_RETRY_MS = 8000;

export function connectLive(
  url: string,
  onFrame: (frame: LiveFrame) => void,
  onOpen: () => void,
  onClose: () => void,
): () => void {
  let socket: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let delay = FIRST_RETRY_MS;
  let stopped = false;

  const open = () => {
    if (stopped) return;
    socket = new WebSocket(url);

    socket.onopen = () => {
      delay = FIRST_RETRY_MS;
      onOpen();
    };

    socket.onmessage = (event) => {
      let frame: LiveFrame;
      try {
        frame = JSON.parse(event.data as string) as LiveFrame;
      } catch {
        // A malformed frame is dropped rather than tearing down a working
        // connection. It is not silent: the sequence gap it leaves is counted
        // by the store, which is where a dropped frame is meant to show up.
        return;
      }
      // Outside the try, so an exception in the consumer surfaces instead of
      // being reported as a malformed frame.
      onFrame(frame);
    };

    socket.onclose = () => {
      onClose();
      if (stopped) return;
      timer = setTimeout(open, delay);
      delay = Math.min(delay * 2, MAX_RETRY_MS);
    };

    socket.onerror = () => socket?.close();
  };

  open();

  return () => {
    stopped = true;
    if (timer) clearTimeout(timer);
    socket?.close();
  };
}
