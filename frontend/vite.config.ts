import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// The built shell is served by the api process from the same origin (see Dockerfile).
// Dev/preview proxy target: local api by default; WARP_API can point at a deployed api for visual checks.
export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, ".", "WARP_").WARP_API || "http://localhost:8080";
  const proxy = Object.fromEntries(["/healthz", "/readyz", "/api"].map((p) => [p, { target, changeOrigin: true }]));
  return { base: "/", plugins: [react()], server: { proxy }, preview: { proxy } };
});
