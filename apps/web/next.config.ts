import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    const upstream = process.env.PAIRWISE_API_URL ?? "http://127.0.0.1:8000";
    return [{ source: "/api/:path*", destination: upstream + "/:path*" }];
  },
};

export default config;
