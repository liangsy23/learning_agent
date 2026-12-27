import { defineConfig } from "vite";
export default defineConfig({
  build: {
    rollupOptions: {
      output: {
        // A change to a study card should not invalidate React or the formula
        // renderer. Nginx caches only these content-hashed assets long term.
        manualChunks(id) {
          if (id.includes("/node_modules/katex/")) return "formula";
          if (id.includes("/node_modules/")) return "vendor";
        },
      },
    },
  },
  server: {
    fs: { allow: [".", "../../shared"] },
    proxy: { "/api": process.env.BACKEND_ORIGIN || process.env.ALAN_BACKEND || "http://127.0.0.1:8010" },
  },
});
