import type { NextConfig } from "next";

const devApiOrigin = process.env.SICKLE_DEV_API_ORIGIN;
const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  devIndicators: false,
  ...(devApiOrigin && {
    async rewrites() {
      return [{ source: "/api/:path*", destination: `${devApiOrigin}/api/:path*` }];
    },
  }),
};

export default config;
