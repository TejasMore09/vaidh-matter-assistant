import type { NextConfig } from "next";
import { fileURLToPath } from "node:url";

const dev = process.env.NODE_ENV === "development";

const config: NextConfig = {
  // Static files only: FastAPI serves web/out. Run, event and document IDs travel as query parameters.
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  turbopack: { root: fileURLToPath(new URL(".", import.meta.url)) },
  env: {
    // Empty means "same origin", which is how the built app is served.
    NEXT_PUBLIC_API_BASE: process.env.NEXT_PUBLIC_API_BASE ?? (dev ? "http://127.0.0.1:8765" : ""),
  },
};

export default config;
