/**
 * Station Detail (ROADMAP §15.2). A server shell: the id comes from the route,
 * and every read is client-owned (spec section 6).
 */
import { StationDetail } from "@/components/station/StationDetail";

export default async function StationPage({ params }: PageProps<"/stations/[id]">) {
  const { id } = await params;
  return <StationDetail id={decodeURIComponent(id)} />;
}
