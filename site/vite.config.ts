import { defineConfig } from "vite";

// The viewer builds to dist/, which the Worker serves as static assets (wrangler.jsonc).
// MapLibre gets its own file: it changes far less often than the viewer, so it stays cached.
export default defineConfig({
  root: "viewer",
  build: {
    outDir: "../dist", emptyOutDir: true, target: "es2022", sourcemap: true,
    chunkSizeWarningLimit: 1100,  // MapLibre alone is about 1 MB minified
    rolldownOptions: {
      output: { codeSplitting: { groups: [{ name: "maplibre", test: /node_modules[\\/]maplibre-gl/ }] } },
    },
  },
});
