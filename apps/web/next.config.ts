import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

/** Built as plain files that the API serves. In development, Next.js runs beside the API and passes requests on. */
export default function config(phase: string): NextConfig {
  if (phase !== PHASE_DEVELOPMENT_SERVER) return { output: "export", poweredByHeader: false };
  const backend = process.env.OPENMEET_BACKEND_URL || "http://127.0.0.1:8000";
  return { rewrites: async () => [{ source: "/api/workspace/:path*", destination: `${backend}/api/workspace/:path*` }] };
}
