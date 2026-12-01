import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The built shell is served by the api process from the same origin (see Dockerfile).
export default defineConfig({
  base: "/",
  plugins: [react()],
  server: {
    proxy: { "/healthz": "http://localhost:8080", "/readyz": "http://localhost:8080", "/api": "http://localhost:8080" },
  },
});
