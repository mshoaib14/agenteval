import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // Dataset uploads pass through src/proxy.ts. Matches the API's own limit.
  experimental: { proxyClientMaxBodySize: "10mb" },
};

export default config;
