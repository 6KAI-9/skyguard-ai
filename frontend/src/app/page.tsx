/**
 * The Command Centre (ROADMAP section 15.2). A server shell around a client
 * console: every read is client-owned (spec section 6), so nothing here fetches.
 */
import { Console } from "@/components/Console";

export default function Home() {
  return <Console />;
}
