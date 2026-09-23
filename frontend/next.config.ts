import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Dockerfile precondition 1. Without this `.next/standalone` is never
  // emitted and the runtime stage copies a path that does not exist.
  output: "standalone",
  // Section 3: nothing resolves over the network at demo time. No remote
  // image domains are configured, deliberately.
  images: { remotePatterns: [] },
};

export default nextConfig;
