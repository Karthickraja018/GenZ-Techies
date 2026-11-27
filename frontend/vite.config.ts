import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// In development the API is reached through this proxy, so no CORS setup is needed.
export default defineConfig(({ mode }) => {
  const api = loadEnv(mode, ".", "").API_PROXY || "http://127.0.0.1:8000";
  const proxy = Object.fromEntries(["/api", "/healthz", "/screenshots", "/shop"].map((path) => [path, api]));
  return {
    plugins: [react()],
    server: { port: 5173, proxy },
    preview: { port: 5173, proxy },
  };
});
