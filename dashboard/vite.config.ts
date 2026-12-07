import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// Dev/preview: same-origin /api proxied to the local PatchProof API (127.0.0.1:8000). Override with PATCHPROOF_API_TARGET.
const target = process.env.PATCHPROOF_API_TARGET ?? "http://127.0.0.1:8000";
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": { target, changeOrigin: false } } },
  preview: { proxy: { "/api": { target, changeOrigin: false } } },
});
