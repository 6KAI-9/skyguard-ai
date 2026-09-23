/**
 * A capped window over a stream that never stops arriving.
 *
 * ROADMAP section 15.3 names the live chart as a demo-killing risk: the socket can
 * deliver faster than any renderer, so the cap lives here, in one place, rather
 * than in each chart. Dropping the OLDEST matches the backend's own policy on
 * its subscription queues, so client and server degrade the same way.
 *
 * `push` replaces the array rather than appending in place. The store hands
 * `items()` straight to subscribers, and a selector compares by identity: an
 * array mutated in place is the same object after every frame, so the chart
 * would never learn that anything arrived.
 */
export function createRingBuffer<T>(capacity: number) {
  if (!Number.isInteger(capacity) || capacity < 1) {
    throw new Error(`ring buffer capacity must be a positive integer; got ${capacity}`);
  }
  let items: T[] = [];
  return {
    push(item: T): void {
      const kept = items.length >= capacity ? items.slice(items.length - capacity + 1) : items;
      items = [...kept, item];
    },
    items(): readonly T[] {
      return items;
    },
    size(): number {
      return items.length;
    },
    clear(): void {
      items = [];
    },
  };
}
