// Vite = the tool that turns our React files into a normal web page.
//   npm run dev    -> live-reloading page on http://localhost:5173 while you edit
//   npm run build  -> finished page in web/dist, which the Python server shows
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "./", // relative links, so the built page also works from inside a packaged .exe
  plugins: [react()],
  server: {
    // During `npm run dev`, pass the WebSocket and API calls on to the Python server.
    proxy: {
      "/ws": { target: "ws://127.0.0.1:8765", ws: true },
      "/api": "http://127.0.0.1:8765",
    },
  },
});
