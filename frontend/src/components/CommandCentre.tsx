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
import { AlertStream, AlertTally } from "@/components/bento/AlertStream";
import { CountTiles } from "@/components/bento/CountTiles";
import { Panel } from "@/components/bento/Panel";
import { Failure as Unreachable, Loading } from "@/components/bento/ReadState";
import { StationGrid } from "@/components/bento/StationGrid";
import { NetworkMap } from "@/components/map/NetworkMap";

const CONTAINER: Variants = { hidden: {}, shown: { transition: { staggerChildren: 0.08 } } };
const ITEM: Variants = {
  hidden: { opacity: 0, y: 16 },
  shown: { opacity: 1, y: 0, transition: { type: "spring", stiffness: 170, damping: 26 } },
};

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
      className="grid gap-3 p-3 lg:grid-cols-12 lg:grid-rows-[auto_1fr_auto]"
      variants={CONTAINER}
      initial={reducedMotion ? false : "hidden"}
      animate={entered ? "shown" : "hidden"}
    >
      {/* A fixed height at desktop sizes, not "fill": the top band used to grow
          past the fold and push the station grid — the one panel that compares
          all nine — below it. 31rem keeps India legible and the grid in view. */}
      <motion.div variants={ITEM} className="min-h-[32rem] lg:col-span-5 lg:row-span-2 lg:h-[31rem] lg:min-h-0">
        <Panel title="Network" className="h-full">
          {stationBody((list) => <NetworkMap stations={list} />)}
        </Panel>
      </motion.div>

      <motion.div variants={ITEM} className="lg:col-span-7">
        <Panel title="Stations by state">{stationBody((list) => <CountTiles stations={list} />)}</Panel>
      </motion.div>

      <motion.div variants={ITEM} className="min-h-[20rem] lg:col-span-7 lg:min-h-0">
        <Panel
          title="Alerts"
          className="h-full"
          aside={alerts.data ? <AlertTally alerts={alerts.data.alerts} /> : undefined}
        >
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
