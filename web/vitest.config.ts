import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({ plugins: [react()], test: {
  setupFiles: ["./src/testSetup.ts"],
  // Contrast checks inspect the shipped tokens, rather than a duplicate fixture.
  css: { include: [/tokens\.css\?raw/] },
} });
