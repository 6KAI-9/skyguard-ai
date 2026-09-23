"use client";

/**
 * The Command Centre, in layout C (spec section 5): the map tall on the left,
 * the counts and the alert stream beside it, every station full width beneath.
 *
 * Each panel owns its loading and failure states. A panel whose read failed
 * says the backend is unreachable and that it is retrying; it never renders an
 * empty grid or zero counts, which would state something false about the
 * network. Panels enter with staggered springs; the data inside them does not.
 */
import { motion, useReducedMotion, type Variants } from "motion/react";
import { useAlerts, useStations } from "@/lib/api/queries";
import { AlertStream } from "@/components/bento/AlertStream";
import { CountTiles } from "@/components/bento/CountTiles";
import { LiveStatus } from "@/components/bento/LiveStatus";
import { Panel } from "@/components/bento/Panel";
import { StationGrid } from "@/components/bento/StationGrid";
import { NetworkMap } from "@/components/map/NetworkMap";

const CONTAINER: Variants = { hidden: {}, shown: { transition: { staggerChildren: 0.08 } } };
const ITEM: Variants = {
  hidden: { opacity: 0, y: 16 },
  shown: { opacity: 1, y: 0, transition: { type: "spring", stiffness: 170, damping: 26 } },
};

function Unreachable({ error }: { error: Error }) {
  return (
    <div className="px-5 pb-5" role="alert">
      <p className="text-sm text-text">Backend unreachable — retrying.</p>
      <p className="mt-1 text-xs text-muted">{error.message}</p>
    </div>
  );
}

function Loading({ what }: { what: string }) {
  return <p className="px-5 pb-5 text-sm text-muted">Loading {what}…</p>;
}

export function CommandCentre({ entered = true }: { entered?: boolean }) {
  const reducedMotion = useReducedMotion();
  const stations = useStations();
  const alerts = useAlerts();

  const stationBody = (render: (list: NonNullable<typeof stations.data>["stations"]) => React.ReactNode) =>
    stations.isError ? (
      <Unreachable error={stations.error} />
    ) : stations.data ? (
      render(stations.data.stations)
    ) : (
      <Loading what="stations" />
    );

  return (
    <motion.main
      className="grid gap-3 p-3 lg:grid-cols-12 lg:grid-rows-[auto_minmax(24rem,1fr)_auto]"
      variants={CONTAINER}
      initial={reducedMotion ? false : "hidden"}
      animate={entered ? "shown" : "hidden"}
    >
      <motion.div variants={ITEM} className="min-h-[32rem] lg:col-span-5 lg:row-span-2">
        <Panel title="Network" className="h-full">
          {stationBody((list) => <NetworkMap stations={list} />)}
        </Panel>
      </motion.div>

      <motion.div variants={ITEM} className="lg:col-span-7">
        <Panel title="Stations by state">{stationBody((list) => <CountTiles stations={list} />)}</Panel>
      </motion.div>

      <motion.div variants={ITEM} className="min-h-[20rem] lg:col-span-7">
        <Panel title="Alerts" aside={<LiveStatus />} className="h-full">
          {alerts.isError ? (
            <Unreachable error={alerts.error} />
          ) : alerts.data ? (
            <AlertStream alerts={alerts.data.alerts} />
          ) : (
            <Loading what="alerts" />
          )}
        </Panel>
      </motion.div>

      <motion.div variants={ITEM} className="lg:col-span-12">
        <Panel title="Stations">{stationBody((list) => <StationGrid stations={list} />)}</Panel>
      </motion.div>
    </motion.main>
  );
}
