"use client";

/**
 * The console shell: the cold open over the Command Centre, then the console.
 * The Command Centre carries its own sidebar (ADR-0093); the other pages keep
 * `AppHeader` until the shell reaches them.
 *
 * The Command Centre mounts immediately beneath the entrance, so its reads and
 * the socket start at once and the entrance hides load time rather than adding
 * to it. Its panels stay hidden until the entrance hands over, then settle in.
 */
import { AnimatePresence } from "motion/react";
import { useState } from "react";
import { ColdOpen } from "./ColdOpen";
import { CommandCentre } from "./CommandCentre";

/**
 * Once per page load. Coming back to the Command Centre from another page is
 * navigation, not an entrance, so it does not replay; a reload does.
 */
let entrancePlayed = false;

export function Console() {
  const [opening, setOpening] = useState(!entrancePlayed);
  const done = () => {
    entrancePlayed = true;
    setOpening(false);
  };
  return (
    <>
      <CommandCentre entered={!opening} />
      <AnimatePresence>{opening ? <ColdOpen onDone={done} /> : null}</AnimatePresence>
    </>
  );
}
