import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // changeOrigin ইচ্ছাকৃতভাবে বন্ধ: Host header একই থাকে, তাই Django-র CSRF origin-যাচাই মেলে
      "/api": { target: "http://127.0.0.1:8000" },
      "/healthz": { target: "http://127.0.0.1:8000" },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.js",
    css: false,
  },
});