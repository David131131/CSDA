import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL: "http://127.0.0.1:4187/CSMPA/",
    launchOptions: { executablePath: process.env.CSMPA_CHROME || undefined },
    timezoneId: "America/New_York",
    viewport: { width: 1440, height: 1000 },
  },
  webServer: {
    command:
      "npm run preview -- --host 127.0.0.1 --port 4187 --strictPort --base /CSMPA/",
    url: "http://127.0.0.1:4187/CSMPA/",
    reuseExistingServer: !process.env.CI,
  },
});
