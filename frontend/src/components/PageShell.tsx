"use client";

/**
 * The frame every page shares (ADR-0093): the sidebar, a header with the page's
 * title, and the page's content scrolling beside them.
 *
 * It replaces `AppHeader` and keeps its guarantees: the current page is marked
 * in the sidebar, and the stream's state is on every page. A page that states
 * liveness itself (the Command Centre's network line) passes a `subtitle`; the
 * dropped-frame count is shown regardless, because a gap is never smoothed over
 * (ADR-0063).
 */
import type { ReactNode } from "react";
import { useStations } from "@/lib/api/queries";
import { LiveStatus, StreamGap } from "@/components/bento/LiveStatus";
import { Sidebar, type SidebarPage } from "./Sidebar";

type Props = {
  current: SidebarPage;
  /** Omitted on a page whose content carries its own heading (a station, an alert). */
  title?: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  /** The station the sidebar's tree marks. */
  selected?: string | null;
  children: ReactNode;
};

export function PageShell({ current, title, subtitle, actions, selected = null, children }: Props) {
  const stations = useStations();
  return (
    <div className="flex h-screen overflow-hidden bg-canvas">
      <Sidebar current={current} stations={stations.data?.stations ?? []} selected={selected} />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <header className="flex min-h-[5.5rem] items-center justify-between gap-6 border-b border-rule px-10 py-5">
          <div>
            {title ? <h1 className="text-xl font-semibold text-text">{title}</h1> : null}
            {subtitle ? (
              <p className="mt-1 text-sm text-muted" role="status">
                {subtitle}
              </p>
            ) : null}
          </div>
          <div className="flex items-center gap-5">
            {subtitle ? <StreamGap /> : <LiveStatus />}
            {actions}
          </div>
        </header>
        {children}
      </div>
    </div>
  );
}
