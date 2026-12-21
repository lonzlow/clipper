import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

const page = (p: string) => fileURLToPath(new URL(p, import.meta.url));

export default defineConfig({
  plugins: [react()],
  build: {
    // "/" is the landing page; the app lives at "/app/" (it was the site root before).
    rollupOptions: { input: { landing: page("./index.html"), app: page("./app/index.html") } },
  },
  test: { environment: "jsdom" },
});
