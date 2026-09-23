"use client";

/**
 * The human in the loop (§15.2): accept, reject, or flag as genuine weather.
 *
 * Nothing is pre-selected — the decision is the human's. The buttons disable
 * while a decision is in flight, a failure is said in the backend's words and
 * the buttons come back, and a decision on record is shown as recorded. This is
 * one of the three places the spec allows showpiece motion: the press gives,
 * and the recorded line settles in.
 */
import { AnimatePresence, motion } from "motion/react";
import type { Schemas } from "@/lib/api/client";
import { useFeedback } from "@/lib/api/mutations";
import { DECISION_LABEL } from "@/lib/format/labels";

type Decision = Schemas["HumanDecision"];

const CHOICES: { decision: Decision; label: string; meaning: string }[] = [
  { decision: "confirmed", label: "Accept", meaning: "The sensor is at fault" },
  { decision: "false_alarm", label: "Reject", meaning: "Nothing is wrong here" },
  { decision: "genuine", label: "Flag as genuine", meaning: "The weather really did this" },
];

export function FeedbackControls({ alertId, recorded }: { alertId: string; recorded: Decision | null | undefined }) {
  const feedback = useFeedback(alertId);
  const onRecord = feedback.data?.decision ?? recorded ?? null;

  return (
    <div className="grid gap-4">
      <div className="grid gap-2 sm:grid-cols-3">
        {CHOICES.map(({ decision, label, meaning }) => (
          <motion.button
            key={decision}
            type="button"
            disabled={feedback.isPending}
            onClick={() => feedback.mutate({ decision })}
            whileTap={{ scale: 0.96 }}
            transition={{ type: "spring", stiffness: 400, damping: 22 }}
            className={`flex flex-col items-start gap-1 border px-4 py-3 text-left disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
              onRecord === decision ? "border-accent bg-control" : "border-rule hover:border-rule-strong"
            }`}
            style={{ borderRadius: "var(--sg-radius-badge)" }}
          >
            <span className="text-sm font-medium text-text">{label}</span>
            <span className="text-xs text-muted">{meaning}</span>
          </motion.button>
        ))}
      </div>
      <AnimatePresence mode="wait">
        {feedback.isError ? (
          <motion.p key="error" role="alert" className="text-sm text-text" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
            {feedback.error.message}
          </motion.p>
        ) : onRecord ? (
          <motion.p
            key={onRecord}
            role="status"
            className="text-sm text-text"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ type: "spring", stiffness: 170, damping: 26 }}
          >
            Recorded: {DECISION_LABEL[onRecord]}.
          </motion.p>
        ) : (
          <p className="text-xs text-muted">No decision recorded yet.</p>
        )}
      </AnimatePresence>
    </div>
  );
}
