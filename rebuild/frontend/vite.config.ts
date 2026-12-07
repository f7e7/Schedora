import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": process.env.SCHEDORA_API_TARGET ?? "http://127.0.0.1:8001",
    },
  },
});
