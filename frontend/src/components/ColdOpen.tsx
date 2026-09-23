"use client";

/**
 * The entrance, in place of a landing page (spec section 7).
 *
 * The one place the display scale is used: the wordmark and the question the
 * product exists to answer, on an absolute-black stage, then out of the way.
 * The console loads beneath it, so the entrance costs no time the reads were
 * not already taking. It ends by itself, on any click, on any key — rehearsal is
 * never held hostage to it — and it does not play at all under reduced motion.
 *
 * Reduced motion is read from the media query directly rather than from
 * motion's cached hook, so the decision is made fresh on every mount.
 */
import { motion } from "motion/react";
import { useCallback, useEffect, useRef } from "react";

/** How long the entrance holds before handing over. A chosen pace, not a measurement. */
const DURATION_MS = 2800;

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

export function ColdOpen({ onDone }: { onDone: () => void }) {
  const finished = useRef(false);
  const finish = useCallback(() => {
    if (finished.current) return;
    finished.current = true;
    onDone();
  }, [onDone]);

  useEffect(() => {
    if (prefersReducedMotion()) {
      finish();
      return;
    }
    const timer = setTimeout(finish, DURATION_MS);
    const onKey = () => finish();
    window.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
    };
  }, [finish]);

  return (
    <motion.div
      className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-stage px-6"
      onClick={finish}
      initial={{ opacity: 1 }}
      exit={{ opacity: 0, transition: { duration: 0.5 } }}
    >
      <motion.h1
        className="text-7xl font-semibold tracking-tight text-text sm:text-8xl"
        initial={{ opacity: 0, y: 24 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ type: "spring", stiffness: 170, damping: 26 }}
      >
        SkyGuard
      </motion.h1>
      <motion.p
        className="mt-6 max-w-xl text-center text-xl text-muted"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.6, duration: 0.6 }}
      >
        Is this reading the weather, or the sensor?
      </motion.p>
      <motion.div
        aria-hidden="true"
        className="mt-10 h-px w-64 origin-left bg-rule-strong"
        initial={{ scaleX: 0 }}
        animate={{ scaleX: 1 }}
        transition={{ delay: 0.9, duration: DURATION_MS / 1000 - 1.2, ease: "linear" }}
      />
      <button
        type="button"
        onClick={(event) => {
          event.stopPropagation();
          finish();
        }}
        className="absolute bottom-8 right-8 rounded-full border border-rule px-4 py-1.5 text-xs text-muted hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        Skip intro
      </button>
    </motion.div>
  );
}
