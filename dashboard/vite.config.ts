import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The dashboard is static + talks to the Flask API. In dev, proxy /api to `codeagent serve`
// so there's no CORS dance; in prod the Flask app serves the built bundle from the same origin.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": "http://localhost:8000" },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
