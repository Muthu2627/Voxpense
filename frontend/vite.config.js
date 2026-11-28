import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import svgr from "vite-plugin-svgr";

// In development, Vite runs on 5173 and forwards /api calls to FastAPI on 8000.
export default defineConfig({
  plugins: [react(), svgr()],
  server: {
    port: 5173,
    proxy: { "/api": "http://localhost:8000" },
  },
});
