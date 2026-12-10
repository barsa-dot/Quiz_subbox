import { defineConfig } from "vitest/config";
import { loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const environment = loadEnv(mode, ".", "MC_");
  return {
    plugins: [react()],
    server: {
      proxy: {
        "/api": environment.MC_API_TARGET ?? "http://127.0.0.1:8000",
      },
    },
  };
});
