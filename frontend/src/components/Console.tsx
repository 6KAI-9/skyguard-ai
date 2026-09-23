"use client";

/**
 * The console shell: the cold open over the Command Centre, then the console.
 *
 * The Command Centre mounts immediately beneath the entrance, so its reads and
 * the socket start at once and the entrance hides load time rather than adding
 * to it. Its panels stay hidden until the entrance hands over, then settle in.
 */
import { AnimatePresence } from "motion/react";
import { useState } from "react";
import { ColdOpen } from "./ColdOpen";
import { CommandCentre } from "./CommandCentre";

export function Console() {
  const [opening, setOpening] = useState(true);
  return (
    <>
      <header className="flex items-baseline justify-between px-6 pt-5 pb-2">
        <p className="text-lg font-semibold tracking-tight text-text">
          SkyGuard <span className="font-normal text-muted">Command Centre</span>
        </p>
      </header>
      <CommandCentre entered={!opening} />
      <AnimatePresence>{opening ? <ColdOpen onDone={() => setOpening(false)} /> : null}</AnimatePresence>
    </>
  );
}
