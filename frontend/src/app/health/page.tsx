/** Sensor Health (ROADMAP §15.2). Every read is client-owned (spec section 6). */
import { SensorHealth } from "@/components/health/SensorHealth";

export default function HealthPage() {
  return <SensorHealth />;
}
