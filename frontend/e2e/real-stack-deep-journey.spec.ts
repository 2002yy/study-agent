import { expect, test, type Page } from "@playwright/test";

/**
 * S2-C4: the deep-research user journey on the real stack.
 *
 * The backend is the production FastAPI app with real routes, services and
 * SQLite; only the model and the external gateway are deterministic. The
 * browser is the real React app. The journey must show progress, the answer and
 * the pages that were actually read, and a stop must survive a reload and be
 * retryable.
 */

const API = "http://127.0.0.1:8000";
const STORE = "study-agent-react-session";
const QUERY = "请深度研究：OMEGA protocol latency comparison";

async function send(page: Page, text: string) {
  const composer = page.getByLabel("输入学习问题");
  await composer.fill(text);
  await page.getByRole("button", { name: "发送" }).click();
}

async function storedRunId(page: Page) {
  await page.waitForFunction((key) => {
    const raw = localStorage.getItem(key);
    if (!raw) return false;
    return Boolean(JSON.parse(raw).workspace?.webLookupRunId);
  }, STORE);
  return page.evaluate(
    (key) => JSON.parse(localStorage.getItem(key) ?? "{}").workspace.webLookupRunId,
    STORE,
  ) as Promise<string>;
}

async function run(page: Page, id: string) {
  const response = await page.request.get(`${API}/research-runs/${id}`);
  expect(response.ok()).toBe(true);
  return response.json();
}

async function latestRun(page: Page) {
  const response = await page.request.get(`${API}/research-runs`);
  expect(response.ok()).toBe(true);
  const payload = await response.json();
  return (payload.runs?.[0] ?? { id: "", status: "" }) as {
    id: string;
    status: string;
  };
}

/**
 * The assistant message that carries the answer.
 *
 * The same answer text also appears in the session sidebar subtitle and in the
 * "continue current task" card, so a bare getByText matches three elements and
 * Playwright's strict mode rejects it. Scope the assertion to the transcript
 * message instead of loosening it.
 */
function answerMessage(page: Page, text: string | RegExp) {
  return page
    .getByRole("article", { name: "纳西妲的消息" })
    .filter({ hasText: text });
}

test.beforeEach(async ({ request }) => {
  expect((await request.post(`${API}/__e2e__/reset`)).ok()).toBe(true);
});

test("deep research shows live progress, the answer, and its read sources", async ({
  page,
}) => {
  await page.goto("/");
  await send(page, QUERY);

  // Live progress is visible while the run is still working.
  await expect(
    page.getByRole("status").filter({ hasText: /研究|搜索|读取|整理/ }).first(),
  ).toBeVisible({ timeout: 15_000 });

  // The final research turn is evidence-only; its read pages are visible now.
  const findings = page.getByLabel("已读资料摘录");
  await expect(findings).toBeVisible({ timeout: 30_000 });
  await expect(findings.locator("details")).toHaveJSProperty("open",false);
  await findings.locator("summary").click();
  await expect(findings.getByText(/DEEP-OBSERVATION-42/).first()).toBeVisible();
  await expect(findings.getByRole("link", { name: /Baseline evidence/ }))
    .toHaveAttribute("href","https://example.test/deep-baseline");
  await expect(
    findings.getByRole("link", { name: /Baseline evidence/ }),
  ).toBeVisible();

  // The completed run is selected for the next chat turn.
  await expect(
    page.getByText("恢复结果已设为下一轮聊天资料。"),
  ).toBeVisible({ timeout: 30_000 });
  await send(page, "基于上面的资料，OMEGA 协议的延迟结论是什么？");
  // The follow-up answer may repeat the marker; the research answer is the one
  // that also carries its read-source excerpt.
  const answer = answerMessage(page, "DEEP-ANSWER-OK").filter({
    has: page.getByLabel("已读资料摘录"),
  });
  await expect(answer).toHaveCount(1);
  await expect(answer).toBeVisible({ timeout: 40_000 });

  const id = await storedRunId(page);
  const completed = await run(page, id);
  expect(completed.status).toBe("completed");
  expect(completed.research_context.research_mode).toBe("deep");
  // The autonomous engine records the tool calls it actually made; the test
  // checks the user-visible outcome (a page was read and a follow-up searched),
  // not the retired deep.notes / fixed-round structure.
  const calls = (completed.research_context.tool_trace?.calls ?? []) as Array<{
    name?: string;
    arguments?: { url?: string; query?: string };
  }>;
  const readUrls = calls
    .filter((call) => call.name === "web_read")
    .map((call) => call.arguments?.url ?? "");
  expect(readUrls).toContain("https://example.test/deep-baseline");
  expect(
    calls.some(
      (call) =>
        call.name === "web_search" &&
        (call.arguments?.query ?? "").includes("FOLLOWUP"),
    ),
  ).toBe(true);

  // The answer and the sources are durable: a refresh shows the same turn.
  await page.reload();
  const restored = answerMessage(page, "DEEP-ANSWER-OK").filter({
    has: page.getByLabel("已读资料摘录"),
  });
  await expect(restored).toHaveCount(1);
  await expect(restored).toBeVisible({
    timeout: 20_000,
  });
  const savedSources = restored.getByLabel("已读资料摘录");
  await savedSources.locator("summary").click();
  await expect(savedSources.getByText(/DEEP-OBSERVATION-42/).first()).toBeVisible();
  await expect(savedSources.getByRole("link", { name: /Baseline evidence/ }))
    .toHaveAttribute("href","https://example.test/deep-baseline");
  await expect(page.getByText("研究已停止")).toHaveCount(0);
});

test("a stopped deep run survives reload and retry finishes the same run", async ({
  page,
}) => {
  await page.goto("/");
  await send(page, QUERY);
  await expect
    .poll(async () =>
      ["pending", "running"].includes((await latestRun(page)).status),
    )
    .toBe(true);
  await page.getByRole("button", { name: "停止" }).click();
  await expect.poll(async () => (await latestRun(page)).status).toBe("cancelled");
  const id = (await latestRun(page)).id;

  // A stopped run starts no more work: wait, then compare the durable calls.
  const cancelled = await run(page, id);
  const callsAtStop = (cancelled.research_context.tool_trace?.calls ?? []).length;
  await page.waitForTimeout(800);
  expect((await run(page, id)).research_context.tool_trace?.calls.length ?? 0).toBe(
    callsAtStop,
  );

  await page.reload();
  await expect(page.getByText("研究已停止").first()).toBeVisible();
  expect(await storedRunId(page)).toBe(id);

  await page.getByRole("button", { name: "重试研究" }).click();
  await expect(
    page.getByText("恢复结果已设为下一轮聊天资料。"),
  ).toBeVisible({ timeout: 40_000 });
  await expect.poll(async () => (await run(page, id)).status).toBe("completed");

  const completed = await run(page, id);
  expect(completed.id).toBe(id);
  expect(completed.research_context.research_mode).toBe("deep");
  // The retry resumed this same run and read its own deep page.
  const resumedCalls = (completed.research_context.tool_trace?.calls ?? []) as Array<{
    name?: string;
    arguments?: { url?: string };
  }>;
  expect(
    resumedCalls
      .filter((call) => call.name === "web_read")
      .map((call) => call.arguments?.url ?? ""),
  ).toContain("https://example.test/deep-baseline");
});
