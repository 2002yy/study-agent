import { expect, test, type BrowserContext, type Page } from "@playwright/test";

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

async function sendUnrelatedQuestion(page: Page) {
  const request = page.waitForRequest(req => req.url().endsWith("/chat/stream"));
  await send(page, "换个话题，写一句问候语");
  const stream = await request;
  expect(stream.postDataJSON()).toMatchObject({ web_context_run_id: null, web_context: "" });
  const response = await stream.response();
  expect(response?.ok()).toBe(true);
  await response?.finished();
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
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toBeVisible();
  await expect(findings.locator("details")).toHaveJSProperty("open", true);
  await expect(page.getByText(/本地学习工作台已就绪/)).toHaveCount(0);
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

test("reload during preparation follows the owner without restarting and offers one-shot reuse", async ({ page }) => {
  const writes: string[] = [];
  page.on("request", request => {
    if (request.method() === "POST" && /\/(chat\/stream|research-runs)(\/|$)/.test(request.url())) {
      writes.push(request.url());
    }
  });
  await page.goto("/");
  await send(page, QUERY);
  const id = await storedRunId(page);
  const live = await run(page, id);
  expect(live.status).toBe("running");
  expect(live.can_resume).toBe(false);
  const sessionPath = `/sessions/${live.owner_thread_id}`;
  let detailReads = 0;
  const resumeReads = { restoring: 0, committed: 0 };
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET") return;
    if (path === sessionPath) detailReads++;
    if (path === `${sessionPath}/learning-resume`) {
      // The second detail read follows the terminal status of this turn.
      if (detailReads < 2) resumeReads.restoring++;
      else resumeReads.committed++;
    }
  });
  await page.reload();
  await expect(page.getByText(QUERY, { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "继续研究" })).toHaveCount(0);
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toHaveCount(1, { timeout: 20_000 });
  // The committed answer, not the cached draft, invalidates the learning status.
  expect(resumeReads.restoring).toBe(1);
  await expect.poll(() => resumeReads.committed).toBe(1);
  const detail = await (await page.request.get(`${API}/sessions/${live.owner_thread_id}`)).json();
  expect(detail.turns).toHaveLength(1);
  expect(detail.turns[0]).toMatchObject({
    turn_id: live.research_context.owner.turn_id,
    status: "completed",
    assistant_message: expect.stringContaining("DEEP-ANSWER-OK"),
    rag_snapshot: { web_tools: { run_id: id } },
  });
  const recovered = page.getByRole("status").filter({ hasText: "已找回研究资料" });
  await expect(recovered).toBeVisible({ timeout: 20_000 });
  expect(writes).toHaveLength(1);
  expect((await run(page, id)).status).toBe("completed");
  await expect(recovered.locator("details")).toHaveJSProperty("open", false);
  await recovered.getByText("已读 2 个来源").click();
  await expect(recovered.getByRole("link", { name: "Baseline evidence" }))
    .toHaveAttribute("href", "https://example.test/deep-baseline");
  await expect(recovered.getByRole("link", { name: "Follow-up evidence" }))
    .toHaveAttribute("href", "https://example.test/deep-followup");
  await recovered.getByRole("button", { name: "下次提问使用" }).click();
  await expect(page.getByRole("button", { name: "取消使用" })).toBeVisible();
  const next = page.waitForRequest(request => request.url().endsWith("/chat/stream"));
  await send(page, "基于上面的资料，OMEGA 协议的延迟结论是什么？");
  expect((await next).postDataJSON()).toMatchObject({ session_id: live.owner_thread_id, web_context_run_id: id });
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toHaveCount(2);
  await expect(page.getByRole("button", { name: "取消使用" })).toHaveCount(0);
  // One further read for the saved follow-up, none for its transient empty key.
  await expect.poll(() => resumeReads.committed).toBe(2);
  await page.reload();
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toHaveCount(2);
  await expect(page.getByText("已找回研究资料")).toHaveCount(0);
  await sendUnrelatedQuestion(page);
});

test("a truncated stream follows the original turn and keeps a draft without resubmitting", async ({ page }) => {
  let writes = 0;
  page.on("request", req => {
    if (req.method() === "POST" && req.url().endsWith("/chat/stream")) writes++;
  });
  // Drop the transport only after the first complete research event. The
  // response, turn ownership, status reads and committed answer are real.
  await page.addInitScript(() => {
    const original = window.fetch.bind(window);
    window.fetch = async (...args) => {
      const response = await original(...args);
      if (!response.url.endsWith("/chat/stream") || !response.body) return response;
      let text = "";
      const decoder = new TextDecoder();
      return new Response(response.body.pipeThrough(new TransformStream({
        transform(chunk, controller) {
          controller.enqueue(chunk);
          text += decoder.decode(chunk, { stream: true });
          if (text.includes("event: research") && text.includes("\n\n")) controller.terminate();
        },
      })), { headers: response.headers });
    };
  });
  await page.goto("/");
  await send(page, QUERY);
  await expect(page.getByLabel("追加方式")).toBeVisible();
  const composer = page.getByLabel("输入学习问题");
  await composer.fill("尚未发送的下一题");
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toHaveCount(1, { timeout: 20000 });
  await expect(composer).toHaveValue("尚未发送的下一题");
  await expect(page.getByText(/生成中断：/)).toHaveCount(0);
  expect(writes).toBe(1);
});

test("two reconnected tabs share one supplement and the next round receives it", async ({ page, context }) => {
  await page.goto("/");
  await send(page, QUERY);
  const id = await storedRunId(page);
  const peer = await context.newPage();
  await Promise.all([page.reload(), peer.goto("/")]);
  const text = "只比较高负载 LATENCY-95";
  await Promise.all([page, peer].map(async tab => {
    await expect(tab.getByLabel("追加方式")).toHaveValue("steer", { timeout: 4000 });
    await tab.getByLabel("输入学习问题").fill(text);
  }));
  await Promise.all([page, peer].map(tab => tab.getByRole("button", { name: "追加要求" }).click()));
  await expect.poll(async () => (await run(page, id)).status, { timeout: 20000 }).toBe("completed");
  const saved = await run(page, id);
  expect(saved.research_context.deep.steering).toHaveLength(1);
  expect(saved.research_context.deep.steering[0].delivered_in_round).toBeGreaterThan(0);
  expect(saved.research_context.tool_trace.calls.some((row: { arguments: { query?: string } }) =>
    row.arguments.query?.includes("LATENCY-95"))).toBe(true);
  for (const tab of [page, peer]) {
    await expect(answerMessage(tab, "DEEP-ANSWER-OK")).toHaveCount(1, { timeout: 15000 });
    await expect(tab.getByText(text, { exact: true })).toHaveCount(1);
    await expect(tab.getByText("已交给研究器", { exact: true })).toBeVisible();
    await expect(tab.getByText("已找回研究资料")).toBeVisible();
  }
  expect((await latestRun(page)).id).toBe(id);
});

test("lost queue acknowledgement restores the same attachment answer across tabs", async ({ page, context }) => {
  await verifyQueueRecovery(page, context, "lost-response");
});

test("lost queue requests recover from saved answers without writing a receipt", async ({ page, context }) => {
  await verifyQueueRecovery(page, context, "lost-requests");
});

async function verifyQueueRecovery(page: Page, context: BrowserContext, failure: "lost-response" | "lost-requests") {
  await page.goto("/");
  await send(page, QUERY);
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toBeVisible({ timeout: 20_000 });
  const id = await storedRunId(page);
  const live = await run(page, id);
  const files = [
    { name: "first-evidence.txt", mimeType: "text/plain", buffer: Buffer.from("项目 A 的编号是 AX7-2048。") },
    { name: "second-evidence.txt", mimeType: "text/plain", buffer: Buffer.from("项目 B 的编号是 BY9-4096。") },
  ];
  await page.locator('.composer-attachments input[type="file"]').setInputFiles(files);
  for (const file of files) {
    await expect(page.getByRole("button", { name: `取消选择附件 ${file.name}`, exact: true }))
      .toHaveAttribute("aria-pressed", "true");
  }
  const response = await page.request.get(`${API}/sessions/${live.owner_thread_id}/attachments`);
  const ids = (await response.json()).attachments.map((a: { id: string }) => a.id).sort();
  expect(ids).toHaveLength(2);
  const queued = await page.request.post(`${API}/research-runs/${id}/queue`, { data: {
    request_id: "queue_delivery", content: "请从本轮选择的两份附件中读取并列出两个项目编号。", attachment_ids: ids,
  } });
  expect(queued.ok()).toBe(true);

  const peer = await context.newPage();
  await Promise.all([page.reload(), peer.goto("/")]);
  const button = (tab: Page) => tab.getByRole("button", { name: "发送排队问题" });
  await expect(button(page)).toBeVisible();
  await expect(button(peer)).toBeVisible();
  const draft = peer.getByLabel("输入学习问题");
  await draft.fill("未发送的草稿");
  const submissions: { turn_id: string; attachment_ids: string[] }[] = [];
  context.on("request", request => {
    if (request.method() === "POST" && request.url().endsWith("/chat/stream")) submissions.push(request.postDataJSON());
  });
  const receipts: { version?: number; turnId: string }[] = [];
  const version = (await queued.json()).version;
  await context.route("**/queue/queue_delivery/complete", async route => {
    if (failure === "lost-requests") {
      receipts.push({ turnId: route.request().postDataJSON().turn_id });
      await route.abort("failed");
      return;
    }
    // Commit the first receipt on the server, then lose its response on the wire.
    const result = await route.fetch();
    expect(result.ok()).toBe(true);
    receipts.push({ version: (await result.json()).version, turnId: route.request().postDataJSON().turn_id });
    if (receipts.length === 1) await route.abort("failed");
    else await route.fulfill({ response: result });
  });
  await button(page).click();
  const answer = (tab: Page) => answerMessage(tab, /AX7-2048.*BY9-4096/);
  await expect(answer(page)).toBeVisible();
  await expect.poll(() => receipts.length).toBe(2);
  expect(receipts[1]).toEqual(receipts[0]);
  await button(peer).click();
  await expect(answer(peer)).toBeVisible();
  await expect(draft).toHaveValue("未发送的草稿");
  await expect(button(peer)).toHaveCount(0);
  await page.reload();
  await expect(answer(page)).toBeVisible();
  await expect(button(page)).toHaveCount(0);
  expect(submissions).toHaveLength(1);
  expect(submissions[0].turn_id).toBe("turn_queue_delivery");
  expect(submissions[0].attachment_ids.sort()).toEqual(ids);
  const detail = await run(page, id);
  const list = await (await page.request.get(`${API}/research-runs`)).json();
  const listed = list.runs.find((entry: { id: string }) => entry.id === id);
  expect(detail.version).toBe(failure === "lost-requests" ? version : version + 1);
  expect(detail.research_context.conversation_queue).toMatchObject([
    { id: "queue_delivery", status: "completed", turn_id: "turn_queue_delivery" },
  ]);
  expect(listed.research_context.conversation_queue).toEqual(detail.research_context.conversation_queue);
  expect(receipts).toHaveLength(failure === "lost-requests" ? 4 : 3);
}

test("offline reads recover automatically without replaying a queued question", async ({ page, context }) => {
  await page.goto("/");
  await send(page, QUERY);
  const id = await storedRunId(page);
  await page.reload();
  await page.getByLabel("追加方式").selectOption("queue");
  const text = "下一轮再检查兼容性";
  await page.getByLabel("输入学习问题").fill(text);
  await page.getByRole("button", { name: "加入下一轮" }).click();
  await expect(page.getByText("已保存，待发送")).toBeVisible();
  await context.setOffline(true);
  try {
    await expect(page.getByText(/正在重新连接研究任务/)).toBeVisible();
  } finally {
    await context.setOffline(false);
  }
  await expect(page.getByText("已找回研究资料")).toBeVisible({ timeout: 20000 });
  await page.reload();
  await expect(page.getByText(text, { exact: true })).toHaveCount(1);
  await expect(page.getByRole("button", { name: "发送排队问题" })).toBeVisible();
  const saved = await run(page, id);
  expect(saved.research_context.conversation_queue).toMatchObject([{ content: text, status: "pending" }]);
  expect(saved.research_context.deep.steering).toHaveLength(0);
});

test("a reconnected tab can stop the same operation and restore the terminal state", async ({ page }) => {
  await page.goto("/");
  await send(page, QUERY);
  const id = await storedRunId(page);
  await page.reload();
  await page.getByRole("button", { name: "停止", exact: true }).click({ timeout: 4000 });
  await expect.poll(async () => (await run(page, id)).status).toBe("cancelled");
  await expect(page.getByText("研究已停止").first()).toBeVisible();
  const owner = (await run(page, id)).research_context.owner;
  await expect.poll(async () =>
    (await (await page.request.get(`${API}/chat/turns/${owner.turn_id}/status`)).json()).status
  ).toBe("cancelled");
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toHaveCount(0);
  await page.reload();
  expect(await storedRunId(page)).toBe(id);
  await expect(page.getByRole("button", { name: "重试研究" })).toBeVisible();
});

test("a second research question survives reload without the first run's evidence", async ({ page }) => {
  await page.goto("/");
  await send(page, QUERY);
  await expect(page.getByText("恢复结果已设为下一轮聊天资料。")).toBeVisible({ timeout: 20_000 });
  const previous = await storedRunId(page);
  const next = page.waitForRequest(request => request.url().endsWith("/chat/stream"));
  await send(page, "请深度研究：BETA throughput comparison");
  expect((await next).postDataJSON()).toMatchObject({ web_context_run_id: null, web_context: "" });
  await expect.poll(() => storedRunId(page)).not.toBe(previous);
  const current = await storedRunId(page);
  expect((await run(page, current)).status).toBe("running");
  await page.reload();
  const recovered = page.getByRole("status").filter({ hasText: "已找回研究资料" });
  await expect(recovered).toContainText("BETA throughput comparison", { timeout: 20_000 });
  expect(await storedRunId(page)).toBe(current);
  await sendUnrelatedQuestion(page);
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

test("video notes reopen the chosen part and start a fresh review only on send", async ({page}, info) => {
  test.setTimeout(75_000);
  const url = "https://www.bilibili.com/video/BV1Va4y167wd?p=2";
  await page.goto("/");
  await send(page, "请深度研究：" + url + " 的起跳动作，核对字幕和画面。");
  const save = page.getByRole("button", {name:"保存为资料"});
  await expect(save).toBeVisible({timeout:30000});
  const first = await storedRunId(page);
  await save.click();
  const dialog = page.getByRole("dialog", {name:"保存为资料"});
  const line = dialog.getByRole("checkbox", {name:/字幕.*19.8–20.52/});
  await expect(line).not.toBeChecked();
  await line.check();
  await expect(dialog.getByRole("checkbox", {name:/屏幕文字/})).not.toBeChecked();
  await dialog.getByLabel("标题").fill("跳跃时机");
  await dialog.getByLabel(/我的批注/).fill("换一种起跳方法试试。");
  await page.screenshot({path:info.outputPath("clip-save.png")});
  await dialog.getByRole("button", {name:"保存到我的资料"}).click();
  await expect(dialog).toHaveCount(0);
  await page.reload();
  await expect(save).toBeVisible();
  const fresh = page.getByRole("button", {name:"新会话", exact:true});
  if (!(await fresh.isVisible())) await page.getByLabel("打开会话历史").click();
  await fresh.click();
  await page.getByRole("button",{name:"仍然开始新会话"}).click();
  // Wait for the new session snapshot before opening role settings: the
  // sessionId effect resets roleSettingsOpen, so an early click can detach the
  // role picker mid-refresh (observed as an occasional 75s click timeout).
  await expect(page.locator("article.message.user")).toHaveCount(0);
  await page.getByRole("button",{name:"对话设置",exact:true}).click();
  await page.getByRole("button",{name:"大肥鱼",exact:true}).click();
  const welcome = page.getByRole("region",{name:"大肥鱼的开场"});
  await welcome.getByRole("button",{name:"从摘记找话题"}).click();
  await welcome.getByRole("button",{name:"跳跃时机"}).click();
  await expect(welcome).toContainText("能对得上吗");
  const tabs = page.getByRole("navigation",{name:"阅读工作区"});
  const mobile = await tabs.isVisible();
  await page.screenshot({path:info.outputPath("clip-welcome.png")});
  await welcome.getByRole("button", {name:"换一条"}).click();
  await expect(welcome).toContainText("换一种起跳方法");
  await welcome.getByRole("button", {name:"换一条"}).click();
  await expect(welcome).toContainText("能对得上吗");
  if (mobile) await tabs.getByRole("button",{name:"资料"}).click();
  const paper = page.locator(".discussion-paper");
  await expect(paper.getByRole("link",{name:/字幕/})).toHaveAttribute("href", url + "&t=19");
  await expect(paper).not.toContainText("第七关");
  await expect(paper).toContainText("起跳前先确认落脚点");
  const review = paper.getByRole("button",{name:"复查这段"});
  await review.scrollIntoViewIfNeeded();
  await page.screenshot({path:info.outputPath("clip-read.png")});
  if (mobile) {
    await tabs.getByRole("button",{name:"对话"}).click();
    await welcome.getByRole("button", {name:"一起复查"}).click();
  } else {
    await page.getByLabel("输入学习问题").fill("我的旧草稿");
    await expect(review).toBeDisabled();
    await page.getByLabel("输入学习问题").fill("");
    await review.click();
  }
  const composer = page.getByLabel("输入学习问题");
  await expect(composer).toHaveValue(/^请深度研究：.*p=2.*19.8–20.52/);
  await expect(composer).not.toHaveValue(/DEEP-ANSWER-OK|第七关|换一种起跳方法/);
  expect((await latestRun(page)).id).toBe(first);
  await expect(page.locator("article.message.user")).toHaveCount(0);
  await composer.fill((await composer.inputValue()).replace(/我的问题：.*/, "我的问题：落脚点在哪一侧？"));
  await page.getByRole("button",{name:"发送",exact:true}).click();
  await expect(save).toBeVisible({timeout:30000});
  const second = await storedRunId(page);
  expect(second).not.toBe(first);
  const checked = await run(page, second);
  expect(checked.status).toBe("completed");
  expect(checked.query).toContain("落脚点在哪一侧");
  expect(checked.query).toContain("19.8–20.52");
  expect(checked.research_context.tool_trace.evidence_calls).toEqual(expect.arrayContaining([
    expect.objectContaining({name:"web_read", arguments:expect.objectContaining({url, mode:"video"})}),
  ]));
});

test("recover empty answer from saved reads only on explicit request", async ({ page, context }) => {
  const question = QUERY + " [interrupt-answer]";
  const submissions: Record<string, unknown>[] = [];
  page.on("request", request => {
    if (request.method() === "POST" && request.url().endsWith("/chat/stream")) {
      submissions.push(request.postDataJSON());
    }
  });
  await page.goto("/");
  await send(page, question);
  const id = await storedRunId(page);
  const live = await run(page, id);
  const detail = async () => (await (await page.request.get(`${API}/sessions/${live.owner_thread_id}`)).json()).turns;
  await expect.poll(async () => (await detail())[0]?.status, { timeout: 20_000 }).toBe("interrupted");
  const before = await run(page, id);
  const peer = await context.newPage();
  let peerPosts = 0;
  peer.on("request", request => {
    if (request.method() === "POST" && request.url().endsWith("/chat/stream")) peerPosts++;
  });
  await Promise.all([page.reload(), peer.goto("/")]);
  const stale = peer.getByRole("button", { name: "用已读资料生成回答" });
  await expect(stale).toBeVisible();
  const recover = page.getByRole("button", { name: "用已读资料生成回答" });
  await expect(recover).toBeVisible();
  expect(submissions).toHaveLength(1);
  const composer = page.getByLabel("输入学习问题");
  await composer.fill("留给下一个问题");
  await recover.click();
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toHaveCount(1, { timeout: 15_000 });
  await expect(composer).toHaveValue("留给下一个问题");
  await expect(recover).toHaveCount(0);
  expect(submissions).toHaveLength(2);
  const turn = live.research_context.owner.turn_id;
  expect(submissions[1]).toMatchObject({
    answer_only: true, web_context_run_id: id, web_context: "", continuation_of_turn_id: turn,
    turn_id: turn, user_input: question, partial_reply: "", chat_history: [],
  });
  expect(submissions[1].operation_id).not.toBe(submissions[0].operation_id);
  await stale.click();
  await expect(answerMessage(peer, "DEEP-ANSWER-OK")).toHaveCount(1);
  expect(peerPosts).toBe(0);
  expect((await run(page, id)).version).toBe(before.version);
  expect((await latestRun(page)).id).toBe(id);
  expect(await detail()).toEqual([expect.objectContaining({ turn_id: turn, status: "completed" })]);
  await page.reload();
  await expect(answerMessage(page, "DEEP-ANSWER-OK")).toHaveCount(1);
  await expect(recover).toHaveCount(0);
  expect(submissions).toHaveLength(2);
});
