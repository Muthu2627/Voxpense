import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import svgr from "vite-plugin-svgr";

// In development, Vite runs on 5173 and forwards /api calls to FastAPI on 8000.
// VITE_PORT / API_PORT change them (e.g. a second copy next to your usual one).
export default defineConfig({
  plugins: [react(), svgr()],
  server: {
    port: Number(process.env.VITE_PORT) || 5173,
    proxy: { "/api": `http://localhost:${process.env.API_PORT || 8000}` },
  },
});
