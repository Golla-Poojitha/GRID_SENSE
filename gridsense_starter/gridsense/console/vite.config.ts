// TEMPORARY - owned by Platform (Member A), replace with the real shell.
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api/v1/triage": { target: "http://127.0.0.1:8004", changeOrigin: true },
      "/api/v1/runs": { target: "http://127.0.0.1:8004", changeOrigin: true },
      "/api/v1/briefing": { target: "http://127.0.0.1:8004", changeOrigin: true },
      "/api/v1/complaints": { target: "http://127.0.0.1:8004", changeOrigin: true },
      "/api": { target: "http://127.0.0.1:8080", changeOrigin: true },
    },
  },
  test: { environment: "jsdom", setupFiles: ["./src/test-setup.ts"] },
});
