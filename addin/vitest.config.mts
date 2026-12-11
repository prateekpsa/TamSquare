import { defineConfig } from "vitest/config";

// Default environment is node (functions and session tests). Component tests under
// tests/taskpane opt in to jsdom with a `// @vitest-environment jsdom` docblock.
export default defineConfig({
  test: {
    environment: "node",
    include: ["tests/**/*.test.{ts,tsx}"],
    restoreMocks: true,
  },
});
