import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the page comes from here and the API from the lab server.
export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 1000 }, // it is served from this computer, so one file is fine
  server: { port: 4710, proxy: { "/api": process.env.GLASSBOX_SERVER ?? "http://127.0.0.1:4700" } },
});
