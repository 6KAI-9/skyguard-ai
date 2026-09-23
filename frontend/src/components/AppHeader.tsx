"use client";

/**
 * The one header every page shares: the wordmark, the three top-level pages,
 * and the stream's state. Station Detail and Alert Investigation are reached
 * from the data (a marker, a row, an alert), not from the header, because each
 * needs an id the header cannot know.
 */
import Link from "next/link";
import { LiveStatus } from "@/components/bento/LiveStatus";

const PAGES = [
  { href: "/", label: "Command Centre" },
  { href: "/health", label: "Sensor Health" },
  { href: "/faultlab", label: "FaultLab" },
] as const;

export type TopLevelPage = (typeof PAGES)[number]["href"] | null;

export function AppHeader({ current }: { current: TopLevelPage }) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4 px-6 pt-5 pb-2">
      <div className="flex items-baseline gap-8">
        <Link href="/" className="text-lg font-semibold tracking-tight text-text">
          SkyGuard
        </Link>
        <nav aria-label="Pages">
          <ul className="flex gap-1">
            {PAGES.map(({ href, label }) => (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={current === href ? "page" : undefined}
                  className={`rounded-full px-3 py-1 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                    current === href ? "bg-control text-text" : "text-muted hover:text-text"
                  }`}
                >
                  {label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </div>
      <LiveStatus />
    </header>
  );
}
