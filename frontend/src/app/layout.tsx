import type { Metadata } from "next";
import "@/styles/tokens.css";
import "./globals.css";
import { fontStack } from "./fonts";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "SkyGuard",
  description: "Automatic Weather Station trust layer",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body
        className="min-h-full"
        style={{ fontFamily: fontStack, background: "var(--sg-canvas)", color: "var(--sg-text)" }}
      >
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
