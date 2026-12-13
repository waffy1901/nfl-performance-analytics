import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:4174";

export default defineConfig({
  testDir: "./tests/browser",
  // Avoid concurrent bursts of chunk requests to the local fixture server.
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  use: { baseURL, browserName: "chromium", serviceWorkers: "block" },
  webServer: {
    command: "python3 -m http.server 4174 --bind 127.0.0.1 --directory out",
    url: baseURL,
    reuseExistingServer: false,
  },
});
