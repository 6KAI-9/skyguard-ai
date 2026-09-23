/**
 * Alert Investigation (ROADMAP §15.2). A server shell: the id comes from the
 * route, and every read is client-owned (spec section 6).
 */
import { AlertInvestigation } from "@/components/alert/AlertInvestigation";

export default async function AlertPage({ params }: PageProps<"/alerts/[id]">) {
  const { id } = await params;
  return <AlertInvestigation id={decodeURIComponent(id)} />;
}
