"use client";

/**
 * The console's sidebar (ADR-0093): the wordmark, the pages, the station tree
 * and the way into FaultLab.
 *
 * A destination is listed only once its page exists (ADR-0092 rule 8), so the
 * design's Alerts and Evidence items wait for their pages. A station in the
 * tree selects it in place on the Command Centre, and opens its own page anywhere else.
 */
import Link from "next/link";
import type { StationSummary } from "@/lib/api/client";
import { useSelection } from "@/lib/state/selection";
import { NavIcon, type IconName } from "@/components/ui/NavIcon";

const PAGES: readonly { href: "/" | "/health" | "/faultlab"; label: string; icon: IconName }[] = [
  { href: "/", label: "Command Centre", icon: "home" },
  { href: "/health", label: "Sensor health", icon: "pulse" },
  { href: "/faultlab", label: "FaultLab", icon: "flask" },
];

export type SidebarPage = (typeof PAGES)[number]["href"] | null;

const city = (name: string) => name.split(" / ")[0];

type Props = { current: SidebarPage; stations: readonly StationSummary[]; selected: string | null };

export function Sidebar({ current, stations, selected }: Props) {
  const select = useSelection((s) => s.select);
  const link = (href: string, active: boolean) =>
    `flex items-center gap-3 rounded-lg px-3 py-2 text-[15px] focus-visible:outline-2 focus-visible:outline-accent ${
      active ? "text-text" : "text-soft hover:text-text"
    }`;
  return (
    <aside className="flex h-screen w-[272px] shrink-0 flex-col border-r border-rule px-5 py-6">
      <Link href="/" className="mb-8 flex items-center gap-2 px-3 text-lg font-semibold text-text">
        <span aria-hidden="true" className="text-selection">▶</span>
        SkyGuard
      </Link>
      <nav aria-label="Pages" className="flex flex-1 flex-col gap-1 overflow-y-auto">
        <Link href="/" aria-current={current === "/" ? "page" : undefined} className={link("/", current === "/")}>
          <NavIcon name="home" />
          Command Centre
        </Link>
        <p className="flex items-center gap-3 px-3 pt-2 text-[15px] text-soft">
          <NavIcon name="folder" />
          Stations
        </p>
        <ul aria-label="Stations" className="ml-5 border-l border-rule pl-3">
          {stations.map((s) => (
            <li key={s.id}>
              <Link
                href={current === "/" ? "/" : `/stations/${encodeURIComponent(s.id)}`}
                onClick={() => select(s.id)}
                aria-current={s.id === selected ? "true" : undefined}
                className={`block truncate whitespace-nowrap py-1.5 text-sm ${s.id === selected ? "text-selection" : "text-soft hover:text-text"}`}
              >
                {s.id} <span className={s.id === selected ? "" : "text-muted"}>{city(s.name)}</span>
              </Link>
            </li>
          ))}
        </ul>
        {PAGES.slice(1).map(({ href, label, icon }) => (
          <Link key={href} href={href} aria-current={current === href ? "page" : undefined} className={link(href, current === href)}>
            <NavIcon name={icon} />
            {label}
          </Link>
        ))}
        <Link href="/faultlab" className={`${link("/faultlab", false)} mt-2`}>
          <NavIcon name="plus" />
          Inject a fault
        </Link>
      </nav>
      <div className="flex items-center gap-3 px-1 pt-4 text-[15px] text-text">
        <span aria-hidden="true" className="grid h-9 w-9 place-items-center rounded-full bg-control text-xs text-soft">
          DM
        </span>
        Duty meteorologist
      </div>
    </aside>
  );
}
