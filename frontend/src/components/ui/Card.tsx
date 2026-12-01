/**
 * The design's card: a raised near-black surface with a small muted label.
 * A labelled region, so each card is a landmark a screen reader can jump to.
 */
import type { ReactNode } from "react";

export function Card({
  label,
  aside,
  className = "",
  children,
}: {
  label: string;
  aside?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section aria-label={label} className={`rounded-[var(--sg-radius-card)] bg-surface p-5 ${className}`}>
      <div className="mb-2 flex items-center justify-between text-[13px] text-muted">
        <span>{label}</span>
        {aside}
      </div>
      {children}
    </section>
  );
}
