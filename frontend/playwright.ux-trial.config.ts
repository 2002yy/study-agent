import { defineConfig } from "@playwright/test";
import conversation from "./playwright.conversation.config";

export default defineConfig({
  ...conversation,
  testMatch: "composer.ux-trial.ts",
  outputDir: "test-results/ux-trial",
});
