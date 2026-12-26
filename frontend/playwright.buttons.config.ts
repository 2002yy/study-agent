import {defineConfig} from "@playwright/test";
import conversation from "./playwright.conversation.config";

export default defineConfig({
  testDir:"./e2e", testMatch:"button-sweep.trial.ts",
  projects:conversation.projects?.filter(p => ["desktop","mobile"].includes(p.name ?? "")),
  timeout: 900_000, workers:1, outputDir:"test-results/button-sweep", reporter:"line",
  use:{serviceWorkers:"block", acceptDownloads:false},
});
