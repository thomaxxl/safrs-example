import { defineConfig } from "@playwright/test";
if (!process.env.FOLIO_FIXTURE)
  throw Error("Use ./verify.sh to create an isolated workspace");
const baseURL = "http://127.0.0.1:15174";
export default defineConfig({
  testDir: "./tests",
  use: { baseURL },
  webServer: {
    command: "cd .. && .venv/bin/python backend/launch.py",
    url: baseURL + "/healthz",
    env: {
      REVIEW_WORKSPACE: process.env.FOLIO_FIXTURE,
      REVIEW_TOKEN: "",
      REVIEW_PORT: "15174",
    },
    reuseExistingServer: false,
  },
});
