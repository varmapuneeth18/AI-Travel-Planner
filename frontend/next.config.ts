import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Self-contained server bundle, used by the container image (frontend/Dockerfile).
  output: "standalone",
};

export default nextConfig;
