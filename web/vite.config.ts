import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: the React app runs on :5173 and forwards /api to FastAPI on :8000.
// Build: static files in dist/, served by Vercel (or by FastAPI when you run it alone).
export default defineConfig({
  plugins: [react()],
  // Dev: the React app runs on :5173 and forwards /api to FastAPI on :8001.
 server: {
  port: 5173,

  allowedHosts: [
  "america-latinas-effectively-echo.trycloudflare.com",
],

  proxy: {
    "/api": "http://127.0.0.1:8001",
  },
},
  build: {
    target: "es2022",
    rollupOptions: {
      output: {
        // Keep Supabase in its own long-cached file, apart from app code.
        manualChunks(id) {
          if (id.includes("@supabase")) return "supabase";
          if (id.includes("node_modules/react") || id.includes("react-router")) return "react";
        },
      },
    },
  },
});
