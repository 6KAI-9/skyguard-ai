/**
 * The one panel chrome: a surface separated from the canvas by a hairline rule
 * and by value, never by shadow (spec section 2's elevation rule).
 */
export function Panel({
  title,
  aside,
  className = "",
  children,
}: {
  title: string;
  aside?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section
      aria-label={title}
      className={`flex min-h-0 flex-col overflow-hidden border border-rule bg-surface ${className}`}
      style={{ borderRadius: "var(--sg-radius-card)" }}
    >
      <header className="flex items-baseline justify-between gap-4 px-5 pt-4 pb-3">
        <h2 className="text-sm font-medium text-text">{title}</h2>
        {aside}
      </header>
      <div className="min-h-0 flex-1">{children}</div>
    </section>
  );
}
