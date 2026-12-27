import { expect, test, type Page } from "@playwright/test";

const API_BASE = "http://127.0.0.1:8000";
const STORAGE_KEY = "study-agent-react-session";

const FIRST_QUESTION = "带我系统学习二分查找复杂度";
const FIRST_REPLY =
  "我们先建立目标：理解为什么二分查找是 O(log n)。请说明每一轮会怎样改变候选区间？";
const BARE_REPLY =
  "只说“懂了”还不足以确认掌握。请用因果关系解释候选区间怎样变化？";
const CORRECT_EXPLANATION =
  "所以二分查找每轮把候选范围减半，因此问题规模按一半递减，查找次数是对数级，因为只需重复减半直到剩一个元素。";
const CORRECT_REPLY =
  "这段解释已经通过理解验证；下一步把减半过程迁移到查找次数估算。";
const MATERIAL_FILE = "binary-search-boundaries.md";
const MATERIAL_HEADING = "二分查找边界条件";
const MATERIAL_SOURCE_TITLE = "binary-search-boundaries";
const MATERIAL_QUESTION =
  "请根据刚上传的资料，带我系统学习二分查找边界，并先完整讲解：目标值大于中点值时左边界如何更新？";
const MATERIAL_REPLY =
  "根据刚上传的资料，目标值大于中点值时，左边界更新为 mid + 1。请解释为什么不能仍把 mid 留在候选区间。";
const ATTACHMENT_DELIVERY_QUESTION = "请从本轮选择的两份附件中读取并列出两个项目编号。";
const ATTACHMENT_DELIVERY_REPLY =
  "已读取两份本轮附件：AX7-2048 与 BY9-4096；这两个编号来自附件正文，并已用于本次回答。";

type DurableState = {
  database_path: string;
  thread: {
    id: string;
    learning_state: {
      phase?: string;
      confirmed_points?: string[];
      payload?: Record<string, unknown>;
    };
  };
  turns: Array<{
    id: string;
    status: string;
    user_message: string;
    assistant_message: string;
    attachment_refs?: Array<{ attachment_id: string; content_hash: string }>;
    rag_snapshot?: Record<string, unknown>;
  }>;
  summary: {
    status?: string;
    closure_run_id?: string;
  };
};

type RagStatus = {
  index_path: string;
  index_exists: boolean;
  documents: number;
  chunks: number;
  index_version: number;
};

type KnowledgeDocuments = {
  index_path: string;
  index_exists: boolean;
  index_version: number;
  chunks: number;
  documents: Array<{
    document_id: string;
    revision_id: string;
    title: string;
    source_path: string;
    chunks: number;
    evidence_status: string;
  }>;
};

type ClosureList = {
  runs: Array<{
    id: string;
    thread_id: string;
    status: string;
    memory_run?: { status: string; preview: { writable: boolean } } | null;
    thread_summary?: { status?: string };
  }>;
};

type MemoryStatus = {
  writable: boolean;
  files: Array<{ name: string; exists: boolean; preview: string }>;
};

test.beforeEach(async ({ request }) => {
  const response = await request.post(`${API_BASE}/__e2e__/reset`);
  expect(response.ok()).toBe(true);
});

function assistantMessage(page: Page, text: string) {
  return page
    .getByRole("region", { name: "学习对话" })
    .locator("article.message.assistant")
    .filter({ hasText: text })
    .last()
    .getByText(text, { exact: true });
}

async function activeSessionId(page: Page): Promise<string> {
  await page.waitForFunction(
    ({ key }) => {
      const raw = window.localStorage.getItem(key);
      if (!raw) return false;
      try {
        const parsed = JSON.parse(raw) as {
          workspace?: { singleChatSessionId?: string; lastSessionId?: string };
        };
        return Boolean(
          parsed.workspace?.singleChatSessionId ?? parsed.workspace?.lastSessionId,
        );
      } catch {
        return false;
      }
    },
    { key: STORAGE_KEY },
  );
  return page.evaluate(({ key }) => {
    const parsed = JSON.parse(window.localStorage.getItem(key) ?? "{}") as {
      workspace?: { singleChatSessionId?: string; lastSessionId?: string };
    };
    const sessionId =
      parsed.workspace?.singleChatSessionId ?? parsed.workspace?.lastSessionId;
    if (!sessionId) throw new Error("Active session was not persisted");
    return sessionId;
  }, { key: STORAGE_KEY });
}

async function jsonFrom<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(`${API_BASE}${path}`);
  expect(response.ok()).toBe(true);
  return (await response.json()) as T;
}

async function durableState(page: Page, sessionId: string): Promise<DurableState> {
  // A complete visible token can arrive before the turn-end transaction commits.
  await expect.poll(async () => {
    const state = await jsonFrom<DurableState>(page, `/__e2e__/state/${encodeURIComponent(sessionId)}`);
    return state.turns.some(turn => turn.status === "streaming" || turn.status === "pending");
  }).toBe(false);
  return jsonFrom<DurableState>(
    page,
    `/__e2e__/state/${encodeURIComponent(sessionId)}`,
  );
}

async function send(page: Page, text: string) {
  const composer = page.getByLabel("输入学习问题");
  await composer.fill(text);
  await composer.press("Enter");
}

async function openEvidence(page: Page) {
  const toggle = page.getByRole("button", { name: /证据轨迹/ }).last();
  await expect(toggle).toBeVisible();
  await toggle.click();
  // Local upload turns only select evidence; they do not publish a verified citation.
  return page.getByRole("region", { name: "已读取或已选中但未引用" });
}

async function completeReasonedLearning(page: Page): Promise<string> {
  await send(page, FIRST_QUESTION);
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();
  const sessionId = await activeSessionId(page);
  await send(page, CORRECT_EXPLANATION);
  await expect(assistantMessage(page, CORRECT_REPLY)).toBeVisible();
  return sessionId;
}

test("first learning turn crosses React, FastAPI and SQLite then restores", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "对话" })).toBeVisible();
  await expect(page.locator(".topbar").getByRole("heading", { level: 1 })).toHaveCount(1);

  await send(page, FIRST_QUESTION);
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();

  const sessionId = await activeSessionId(page);
  const stored = await durableState(page, sessionId);
  expect(stored.database_path).toContain("real-stack-runtime");
  expect(stored.thread.id).toBe(sessionId);
  expect(stored.turns).toHaveLength(1);
  expect(stored.turns[0]).toMatchObject({
    status: "completed",
    user_message: FIRST_QUESTION,
    assistant_message: FIRST_REPLY,
  });
  expect(stored.thread.learning_state.confirmed_points ?? []).toEqual([]);
  expect(stored.thread.learning_state.phase).not.toBe("answer");

  await page.reload();
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();
  await page.getByText("本会话学习上下文", {exact:true}).click();
  await expect(page.getByRole("region", { name: "继续当前任务" })).toBeVisible();

  const restored = await durableState(page, sessionId);
  expect(restored.turns).toEqual(stored.turns);
  expect(restored.thread.learning_state).toEqual(stored.thread.learning_state);
});

test("a local image thumbnail fits next to the draft and clears on removal", async ({page}, info) => {
  await page.goto("/");
  const input = page.getByLabel("输入学习问题");
  await input.fill("这张图里有哪些细节？");
  await page.locator('.composer-attachments input[type="file"]').setInputFiles("../assets/avatars/dafeiyu_chibi.png");
  const preview = page.locator(".composer-attachment-pick img");
  await expect(preview).toHaveAttribute("src", /^blob:/);
  await expect.poll(() => preview.evaluate(el => (el as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await expect(preview).toBeInViewport();
  await expect(input).toHaveValue("这张图里有哪些细节？");
  await expect(page.getByRole("button",{name:"发送",exact:true})).toBeInViewport();
  await page.screenshot({path:info.outputPath("image.png"), animations:"disabled"});
  await page.getByRole("button",{name:"移除附件 dafeiyu_chibi.png"}).click();
  await expect(preview).toHaveCount(0);
  await expect(page.locator(".composer-attachment-chips")).toHaveCount(0);
  const session = await activeSessionId(page);
  const remaining = await jsonFrom<{attachments:unknown[]}>(page, "/sessions/" + encodeURIComponent(session) + "/attachments");
  expect(remaining.attachments).toEqual([]);
  await expect(input).toHaveValue("这张图里有哪些细节？");
});

test("selected attachment bodies reach the model and its final answer survives reload", async ({
  page,
}) => {
  await page.goto("/");
  await page.locator('.composer-attachments input[type="file"]').setInputFiles([
    {
      name: "first-evidence.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("项目 A 的编号是 AX7-2048。请只根据文档事实回答。"),
    },
    {
      name: "second-evidence.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("项目 B 的编号是 BY9-4096。请与另一份文档交叉核对。"),
    },
  ]);

  for (const filename of ["first-evidence.txt", "second-evidence.txt"]) {
    await expect(
      page.getByRole("button", { name: `取消选择附件 ${filename}`, exact: true }),
    ).toHaveAttribute("aria-pressed", "true");
  }

  await send(page, ATTACHMENT_DELIVERY_QUESTION);
  // The fake provider emits this only when both decoded attachment bodies
  // reached the actual model-message assembly, not merely the upload API.
  await expect(assistantMessage(page, ATTACHMENT_DELIVERY_REPLY)).toBeVisible();

  const sessionId = await activeSessionId(page);
  const stored = await durableState(page, sessionId);
  expect(stored.turns).toHaveLength(1);
  expect(stored.turns[0]).toMatchObject({
    status: "completed",
    user_message: ATTACHMENT_DELIVERY_QUESTION,
    assistant_message: ATTACHMENT_DELIVERY_REPLY,
  });
  expect(stored.turns[0].attachment_refs).toHaveLength(2);
  expect(new Set(stored.turns[0].attachment_refs?.map(ref => ref.attachment_id)).size).toBe(2);

  await page.reload();
  await expect(assistantMessage(page, ATTACHMENT_DELIVERY_REPLY)).toBeVisible();
  const restored = await durableState(page, sessionId);
  expect(restored.turns).toEqual(stored.turns);
});

test("bare understanding is rejected before a reasoned claim commits", async ({
  page,
}) => {
  await page.goto("/");
  await send(page, FIRST_QUESTION);
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();

  const sessionId = await activeSessionId(page);
  await send(page, "懂了");
  await expect(assistantMessage(page, BARE_REPLY)).toBeVisible();

  const rejected = await durableState(page, sessionId);
  expect(rejected.turns).toHaveLength(2);
  expect(rejected.turns.at(-1)).toMatchObject({
    status: "completed",
    user_message: "懂了",
    assistant_message: BARE_REPLY,
  });
  expect(rejected.thread.learning_state.confirmed_points ?? []).toEqual([]);
  expect(rejected.thread.learning_state.phase).not.toBe("transfer");
  expect(rejected.thread.learning_state.payload?.pedagogy_evaluation).toMatchObject({
    final_decision: "reject",
    reasons: ["understanding_asserted_without_reasoning"],
  });

  await send(page, CORRECT_EXPLANATION);
  await expect(assistantMessage(page, CORRECT_REPLY)).toBeVisible();

  const accepted = await durableState(page, sessionId);
  expect(accepted.turns).toHaveLength(3);
  expect(accepted.turns.at(-1)).toMatchObject({
    status: "completed",
    user_message: CORRECT_EXPLANATION,
    assistant_message: CORRECT_REPLY,
  });
  expect(accepted.thread.learning_state.phase).toBe("transfer");
  expect(accepted.thread.learning_state.confirmed_points).toContain(
    CORRECT_EXPLANATION,
  );

  await page.reload();
  await expect(assistantMessage(page, CORRECT_REPLY)).toBeVisible();
  await page.getByText("本会话学习上下文", {exact:true}).click();
  const restoreCard = page.getByRole("region", { name: "继续当前任务" });
  await expect(restoreCard.getByText(CORRECT_EXPLANATION, { exact: true })).toBeVisible();

  const restored = await durableState(page, sessionId);
  expect(restored.thread.learning_state).toEqual(accepted.thread.learning_state);
  expect(restored.turns).toEqual(accepted.turns);
});

test("real Markdown upload activates an index and grounds restored learning", async ({
  page,
}) => {
  await page.goto("/");
  const chooserPromise = page.waitForEvent("filechooser");
  if (!(await page.getByLabel("上传学习资料").filter({visible:true}).isVisible())) await page.getByLabel("打开会话历史").click();
  await page.getByLabel("上传学习资料").filter({visible:true}).click();
  const chooser = await chooserPromise;
  await chooser.setFiles({
    name: MATERIAL_FILE,
    mimeType: "text/markdown",
    buffer: Buffer.from(
      [
        `# ${MATERIAL_HEADING}`,
        "",
        "二分查找用于升序数组，每轮比较中点并缩小候选区间。",
        "当目标值大于中点值时，左边界更新为 mid + 1。",
        "当目标值小于中点值时，右边界更新为 mid - 1。",
        "mid 已经比较过，因此不能继续留在下一轮候选区间。",
      ].join("\n"),
    ),
  });

  await expect(page.getByText("资料已准备好", { exact: true })).toBeVisible();
  await expect(page.getByText(/已索引 1 个文档、\d+ 个片段 · 索引版本 v1/)).toBeVisible();

  const status = await jsonFrom<RagStatus>(page, "/rag/status");
  expect(status.index_exists).toBe(true);
  expect(status.index_path).toContain("real-stack-runtime");
  expect(status.documents).toBe(1);
  expect(status.chunks).toBeGreaterThan(0);
  expect(status.index_version).toBe(1);

  const knowledge = await jsonFrom<KnowledgeDocuments>(
    page,
    "/knowledge-base/documents",
  );
  expect(knowledge.index_exists).toBe(true);
  expect(knowledge.documents).toHaveLength(1);
  expect(knowledge.documents[0]).toMatchObject({
    title: MATERIAL_SOURCE_TITLE,
    evidence_status: "active",
  });
  expect(knowledge.documents[0].revision_id).not.toBe("");

  await page.getByRole("button", { name: "开始系统学习" }).click();
  const composer = page.getByLabel("输入学习问题");
  await expect(composer).toHaveValue(/请基于刚上传的资料开始系统学习/);
  await send(page, MATERIAL_QUESTION);
  await expect(assistantMessage(page, MATERIAL_REPLY)).toBeVisible();

  const sessionId = await activeSessionId(page);
  const stored = await durableState(page, sessionId);
  const ragSnapshot = stored.turns.at(-1)?.rag_snapshot ?? {};
  expect(ragSnapshot).toMatchObject({
    status: "found",
    result_count: 1,
    evidence_snapshot: {
      disclosure_policy: "full",
      refs: [{ title: MATERIAL_SOURCE_TITLE, lifecycle_status: "selected" }],
    },
  });

  const adopted = await openEvidence(page);
  await expect(
    adopted.getByText(MATERIAL_SOURCE_TITLE, { exact: true }),
  ).toBeVisible();

  await page.reload();
  await expect(assistantMessage(page, MATERIAL_REPLY)).toBeVisible();
  const restoredAdopted = await openEvidence(page);
  await expect(
    restoredAdopted.getByText(MATERIAL_SOURCE_TITLE, { exact: true }),
  ).toBeVisible();

  const restored = await durableState(page, sessionId);
  expect(restored.turns).toEqual(stored.turns);
});

test("learning closure previews, hash-commits and restores before archive", async ({
  page,
}) => {
  await page.goto("/");
  const sessionId = await completeReasonedLearning(page);

  const closureButton = page.getByRole("button", { name: "整理学习" }).filter({ visible: true });
  if (!(await closureButton.isVisible())) await page.getByLabel("打开会话历史").click();
  await closureButton.click();
  const review = page.getByTestId("learning-closure-review");
  await expect(review.getByRole("heading", { name: "回顾这次学习" })).toBeVisible();
  await expect(review.getByText(CORRECT_EXPLANATION, { exact: true })).toBeVisible();
  await expect(
    review.getByText("继续当前会话时，可以自行决定下一步。", { exact: true }),
  ).toBeVisible();
  const previewDialog = page.getByRole("dialog", { name: "学习成果" });
  await previewDialog.getByText("高级写入明细", { exact: true }).click();
  const focusPreview = previewDialog
    .locator(".memory-preview-item")
    .filter({ hasText: "当前重点" });
  await expect(
    focusPreview.getByText("下一步练习二分查找边界迁移", { exact: true }),
  ).toBeVisible();

  const previewClosures = await jsonFrom<ClosureList>(
    page,
    "/learning-closure-runs",
  );
  expect(previewClosures.runs).toHaveLength(1);
  expect(previewClosures.runs[0]).toMatchObject({
    thread_id: sessionId,
    status: "preview_ready",
    memory_run: { status: "previewed", preview: { writable: true } },
  });

  await review.getByRole("button", { name: "确认并保存学习成果" }).click();
  await expect(page.getByText("本次已整理", { exact: true })).toBeVisible();

  const committed = await durableState(page, sessionId);
  expect(committed.summary).toMatchObject({
    status: "summarized",
    closure_run_id: previewClosures.runs[0].id,
  });
  const completedClosures = await jsonFrom<ClosureList>(
    page,
    "/learning-closure-runs",
  );
  expect(completedClosures.runs[0]).toMatchObject({
    status: "completed",
    memory_run: { status: "succeeded" },
    thread_summary: { status: "summarized" },
  });

  const memory = await jsonFrom<MemoryStatus>(page, "/memory");
  expect(memory.writable).toBe(true);
  expect(
    memory.files.find((file) => file.name === "current_focus.md"),
  ).toMatchObject({
    exists: true,
  });
  expect(
    memory.files.find((file) => file.name === "current_focus.md")?.preview,
  ).toContain("下一步练习二分查找边界迁移");
  expect(
    memory.files.find((file) => file.name === "progress.md")?.preview,
  ).toContain(CORRECT_EXPLANATION);

  await page.reload();
  await expect(assistantMessage(page, CORRECT_REPLY)).toBeVisible();
  if (!(await page.getByLabel("打开更多学习工具").filter({visible:true}).isVisible())) await page.getByLabel("打开会话历史").click();
  await page.getByLabel("打开更多学习工具").filter({visible:true}).click();
  await page.getByRole("menuitem", { name: /学习成果/ }).click();
  const resultsDialog = page.getByRole("dialog", { name: "学习成果" });
  await expect(resultsDialog.getByText("本次已整理", { exact: true })).toBeVisible();

  await resultsDialog.getByRole("button", { name: "归档并新建" }).click();
  await expect(resultsDialog).toBeHidden();
  const transitionDialog = page.getByRole("dialog", {
    name: "归档当前会话前确认未完成工作",
  });
  await expect(transitionDialog).toContainText("当前会话将进入历史记录");
  await transitionDialog.getByRole("button", { name: "仍然归档并新建" }).click();
  await expect(page.getByRole("region", { name: "开始新任务" })).toBeVisible();

  const sessionsResponse = await jsonFrom<{
    sessions: Array<{ session_id: string; kind: string }>;
  }>(page, "/sessions");
  expect(
    sessionsResponse.sessions.find((session) => session.session_id === sessionId),
  ).toMatchObject({ kind: "archived" });
});

test("quoted replies and edited branches preserve the original conversation", async ({ page }, testInfo) => {
  await page.goto("/");
  await send(page, FIRST_QUESTION);
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();
  const parent = await activeSessionId(page);
  const input = page.getByLabel("输入学习问题");
  const edit = page.getByLabel("编辑为新分支").first();
  await input.fill("为什么？");
  await page.getByLabel("引用问题").click();
  await expect(page.locator(".message-reply")).toContainText(FIRST_QUESTION);
  await expect(edit).toBeDisabled();
  await page.getByLabel("引用回答正文").click();
  await expect(page.locator(".message-reply")).toContainText(FIRST_REPLY);
  await expect(input).toHaveValue("为什么？");
  await page.screenshot({path:testInfo.outputPath("quote.png")});
  await input.press("Enter");
  await expect(page.getByText("引用 · 助手回答")).toBeVisible();
  const before = await durableState(page, parent);
  expect(before.turns).toHaveLength(2);
  expect(before.turns[1].user_message).toContain("> " + FIRST_REPLY);
  await page.reload();
  await page.getByText("引用 · 助手回答").click();
  await expect(page.locator(".sent-passage")).toContainText(FIRST_REPLY);
  await page.getByLabel("编辑为新分支").last().click();
  await page.getByRole("button", {name:"仍然开始新会话"}).click();
  await expect(input).toHaveValue("为什么？");
  await expect(input).toBeInViewport();
  await expect(page.locator("article.message.user")).toHaveCount(0);
  await expect(page.locator(".message-reply")).toHaveCount(0);
  await expect(page.locator(".branch-preview")).toContainText(FIRST_REPLY);
  await page.getByRole("button", {name:"附上原上下文"}).click();
  await expect(page.locator(".message-reply")).toContainText(FIRST_REPLY);
  await page.screenshot({path:testInfo.outputPath("edit.png")});
  await page.getByLabel("取消引用").click();
  await expect(input).toHaveValue("为什么？");
  await send(page, FIRST_QUESTION);
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();
  // Workspace persistence debounces the active session pointer.
  await expect.poll(() => activeSessionId(page)).not.toEqual(parent);
  const child = await activeSessionId(page);
  const after = await durableState(page, child);
  expect(after.turns.map(turn => turn.user_message)).toEqual([FIRST_QUESTION]);
  expect((await durableState(page, parent)).turns).toEqual(before.turns);
  await page.getByRole("button", {name:"原对话", exact:true}).click();
  await expect(page.getByText("引用 · 助手回答")).toBeVisible();
  const branch = page.getByRole("button", {name:"分支 1"});
  await expect(branch).toBeVisible();
  await page.screenshot({path:testInfo.outputPath("branch.png")});
  await branch.click();
  await expect(page.getByRole("button", {name:"原对话", exact:true})).toBeVisible();
  await expect(page.locator("article.message.user")).toHaveCount(1);
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();
  await page.getByLabel("编辑为新分支").click();
  await page.getByRole("button", {name:"仍然开始新会话"}).click();
  await expect(input).toHaveValue(FIRST_QUESTION);
  await page.getByRole("button", {name:"放弃编辑并返回"}).click();
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();
  await expect(input).toHaveValue("");
  await expect(page.getByRole("button", {name:"分支 1"})).toHaveCount(0);
  expect((await durableState(page, child)).turns).toEqual(after.turns);
});

test("personal memories stay in preview until writing is explicitly enabled", async ({page, request}) => {
  const preview = await request.patch(API_BASE + "/runtime/settings", {data:{memory_mode:"preview"}});
  expect((await preview.json()).settings.memory_mode).toBe("preview");
  await page.goto("/");
  await page.getByRole("button", {name:"更多对话操作"}).click();
  await page.getByRole("button", {name:"共同记忆", exact:true}).click();
  const dialog = page.getByRole("dialog", {name:"共同记忆"});
  await expect(dialog.getByText(/当前只预览/)).toBeVisible();
  await expect(dialog.getByRole("button", {name:"添加记忆"})).toHaveCount(0);
  await dialog.getByLabel("关闭共同记忆").click();
  await page.getByLabel("查看隐私设置").click();
  await page.getByRole("combobox", {name:"记忆写入"}).selectOption("confirm_write");
  await page.getByRole("combobox", {name:"跨会话记忆"}).selectOption("ask");
  await page.getByRole("button", {name:"保存记忆与外发策略"}).click();
  await expect(page.getByText("外发数据策略已保存", {exact:true})).toBeVisible();
  const saved = await (await request.get(API_BASE + "/runtime/settings")).json();
  expect(saved.settings.memory_mode).toBe("confirm_write");
  expect(saved.settings.memory_policy).toBe("ask");
  await page.reload();
  await page.getByRole("button", {name:"更多对话操作"}).click();
  await page.getByRole("button", {name:"共同记忆", exact:true}).click();
  await expect(dialog.getByRole("button", {name:"添加记忆"})).toBeVisible();
});

test("personal memories link an indirect reference only after opting in and stay quiet on refusal", async ({page, request}, info) => {
  const path = API_BASE + "/memory/personal";
  const snapshot = await (await request.get(path)).json();
  expect(snapshot.association_enabled).toBe(false);
  const save = await request.patch(path, {data:{
    revision:snapshot.revision, replacement:{topic:"自动化脚本", text:"脚本每天省两秒"},
  }});
  expect(save.ok()).toBe(true);
  const question = "还记得那个亏本的小工具吗？";
  await page.goto("/");
  await send(page, question);
  const absent = page.locator("article.message.assistant").getByText("本轮没有脚本记忆。", {exact:true});
  await expect(absent).toHaveCount(1);
  // Text can render before the stream finishes. The reply controls only
  // appear when sending has ended and the next turn can be submitted.
  const completed = page.getByLabel("引用回答正文");
  await expect(completed).toHaveCount(1);
  await page.getByLabel("查看隐私设置").click();
  const toggle = page.getByRole("checkbox", {name:"记忆联想"});
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await page.getByRole("button", {name:"保存外发策略"}).click();
  await expect(page.getByText("外发数据策略已保存", {exact:true})).toBeVisible();
  await toggle.scrollIntoViewIfNeeded();
  await page.screenshot({path:info.outputPath("association.png")});
  expect((await (await request.get(path)).json()).association_enabled).toBe(true);
  await page.reload();
  await expect(absent).toHaveCount(1);
  await send(page, question);
  await expect(assistantMessage(page, "已读到最初的两秒。")).toBeVisible();
  await expect(completed).toHaveCount(2);
  await send(page, "别再提自动化脚本。");
  await expect(absent).toHaveCount(2);
  await expect(completed).toHaveCount(3);
  const disable = await request.patch(API_BASE + "/runtime/settings", {data:{memory_association:false}});
  expect((await disable.json()).settings.memory_association).toBe(false);
  await send(page, question);
  await expect(absent).toHaveCount(3);
  await expect(completed).toHaveCount(4);
});

test("personal memories respect off, ask and revoke even with the memory panel unopened", async ({page, request}, info) => {
  const question = "自动化脚本还值得吗？";
  const policy = async (value: "ask" | "off") => {
    const result = await request.patch(API_BASE + "/runtime/settings", {data:{memory_policy:value}});
    expect(result.ok()).toBe(true);
    expect((await result.json()).settings.memory_policy).toBe(value);
  };
  const snapshot = await (await request.get(API_BASE + "/memory/personal")).json();
  const create = await request.patch(API_BASE + "/memory/personal", {data:{
    revision:snapshot.revision, replacement:{topic:"自动化脚本", text:"脚本每天省两秒"},
  }});
  expect(create.ok()).toBe(true);
  await policy("off");
  await page.goto("/");
  await send(page, question);
  const noMemory = page.locator("article.message.assistant").getByText("本轮没有脚本记忆。", {exact:true});
  await expect(noMemory).toHaveCount(1);
  await expect(page.getByLabel("引用回答正文")).toHaveCount(1);
  await policy("ask");
  await page.reload();
  await expect(noMemory).toHaveCount(1);
  const decisions = [false, true, false];
  const prompts: string[] = [];
  page.on("dialog", async dialog => {
    prompts.push(dialog.message());
    if (decisions.shift()) await dialog.accept(); else await dialog.dismiss();
  });
  await send(page, question);
  await expect(noMemory).toHaveCount(2);
  expect(prompts[0]).toContain("允许本会话使用跨会话记忆");
  await send(page, question);
  const withMemory = page.locator("article.message.assistant").getByText("已读到最初的两秒。", {exact:true});
  await expect(withMemory).toHaveCount(1);
  const revoke = page.getByRole("button", {name:"撤销本会话记忆授权"});
  await expect(revoke).toBeInViewport();
  await page.screenshot({path:info.outputPath("consent.png")});
  await send(page, question);
  await expect(withMemory).toHaveCount(2);
  expect(prompts).toHaveLength(2);
  await revoke.click();
  await expect(revoke).toHaveCount(0);
  await send(page, question);
  await expect(noMemory).toHaveCount(3);
  expect(prompts).toHaveLength(3);
  await expect(page.getByLabel("引用回答正文")).toHaveCount(5);
});

test("personal memories follow the current topic across sessions, corrections and removal", async ({page}, info) => {
  await page.goto("/");
  const dialog = page.getByRole("dialog", {name:"共同记忆"});
  const open = async () => {
    await page.getByRole("button", {name:"更多对话操作"}).click();
    await page.getByRole("button", {name:"共同记忆", exact:true}).click();
    await expect(dialog).toBeVisible();
  };
  const close = () => dialog.getByLabel("关闭共同记忆").click();
  const nextSession = async () => {
    const fresh = page.getByRole("button", {name:"新会话", exact:true});
    if (!(await fresh.isVisible())) await page.getByLabel("打开会话历史").click();
    await fresh.click();
    await page.getByRole("button", {name:"仍然开始新会话"}).click();
    await expect(page.locator("article.message.user")).toHaveCount(0);
  };
  const question = "自动化脚本还值得吗？";
  await send(page, "我花了两小时，脚本每天省两秒。");
  await expect(page.getByLabel("记住这句话")).toBeVisible();
  await page.getByLabel("记住这句话").click();
  await expect(dialog.getByLabel("希望记住的事")).toHaveValue("我花了两小时，脚本每天省两秒。");
  await dialog.getByLabel("提到什么话题时想起").fill("自动化脚本");
  await page.screenshot({path:info.outputPath("remember.png")});
  await dialog.getByRole("button", {name:"确认记住"}).click();
  await expect(dialog.getByLabel("编辑 自动化脚本")).toBeVisible();
  await close();
  await nextSession();
  await send(page, question);
  await expect(assistantMessage(page, "已读到最初的两秒。")).toBeVisible();
  await expect(page.getByLabel("引用回答正文")).toHaveCount(1);
  await page.reload();
  await open();
  await dialog.getByLabel("编辑 自动化脚本").click();
  await dialog.getByLabel("希望记住的事").fill("我花了两小时，脚本每天省五秒。");
  await dialog.getByRole("button", {name:"保存修改"}).click();
  await expect(dialog.getByText("我花了两小时，脚本每天省五秒。")).toBeVisible();
  await page.screenshot({path:info.outputPath("notes.png")});
  await close();
  await nextSession();
  await send(page, question);
  await expect(assistantMessage(page, "已读到修正后的五秒。")).toBeVisible();
  await open();
  await dialog.getByLabel("移除 自动化脚本").click();
  await expect(dialog.getByText(/已有聊天/)).toBeVisible();
  await dialog.getByRole("button", {name:"确认移除"}).click();
  await expect(dialog.getByText(/这里暂时没有记忆/)).toBeVisible();
  await close();
  await nextSession();
  await send(page, question);
  await expect(assistantMessage(page, "本轮没有脚本记忆。")).toBeVisible();
  await expect(page.getByLabel("引用回答正文")).toHaveCount(1);
});

test("saved discussion survives a fresh workspace and returns only as a draft", async ({ page }, testInfo) => {
  await page.goto("/");
  await send(page, FIRST_QUESTION);
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();
  const save = page.getByRole("button", { name: "保存为资料" });
  await save.click();
  const dialog = page.getByRole("dialog", { name: "保存为资料" });
  await expect(dialog).toContainText(FIRST_QUESTION);
  await expect(dialog).toContainText(FIRST_REPLY);
  await dialog.getByLabel("标题").fill("二分查找的直觉");
  await dialog.getByLabel(/我的批注/).fill("下次试试从十亿个数里猜数字。");
  await page.screenshot({ path: testInfo.outputPath("save.png") });
  await dialog.getByRole("button", { name: "保存到我的资料" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(".sources-library").getByText("讨论摘记 · 二分查找的直觉", { exact: true })).toBeVisible();
  const library = await jsonFrom<KnowledgeDocuments>(page, "/knowledge-base/documents");
  expect(library.documents).toHaveLength(1);
  expect(library.documents[0].evidence_status).toBe("active");

  await page.reload();
  await expect(assistantMessage(page, FIRST_REPLY)).toBeVisible();
  const fresh = page.getByRole("button", { name: "新会话", exact: true });
  if (!(await fresh.isVisible())) await page.getByLabel("打开会话历史").click();
  await fresh.click();
  await page.getByRole("button", { name: "仍然开始新会话" }).click();
  await expect(page.locator("article.message.user")).toHaveCount(0);
  const composer = page.getByLabel("输入学习问题");
  await page.getByRole("button",{name:"对话设置",exact:true}).click();
  await page.getByRole("button",{name:"大肥鱼",exact:true}).click();
  const welcome = page.getByRole("region",{name:"大肥鱼的开场"});
  await welcome.getByRole("button",{name:"从摘记找话题"}).click();
  await welcome.getByRole("button",{name:"二分查找的直觉"}).click();
  await expect(welcome).toContainText("十亿个数");
  await expect(welcome).toContainText("多猜几次");
  await expect(welcome.locator(".fish-face")).toHaveAttribute("data-mood","proud");
  await expect(welcome).not.toContainText(FIRST_REPLY);
  await expect(composer).toHaveValue("");
  const paper = page.locator(".discussion-paper");
  await expect(paper.locator(".heading-2 > svg[aria-hidden=true]")).toHaveCount(3);
  await expect(paper.locator(".heading-2").first()).toHaveCSS("font-size", "14px");
  await expect(paper.locator(".document-text-line[data-line='9']")).toHaveCSS("font-size", "17px");
  await page.screenshot({ path: testInfo.outputPath("revisit.png"), animations:"disabled" });
  if (page.viewportSize()!.width > 1100) {
    const profile = page.locator(".session-sidebar .workspace-menu-trigger");
    await expect(profile.locator(".workspace-service")).toHaveCSS("font-size", "12px");
    await profile.press("Enter");
    await expect(page.locator(".session-sidebar .workspace-usage")).toBeInViewport();
    await page.screenshot({path:testInfo.outputPath("profile.png"), animations:"disabled"});
    await profile.press("Escape");
    await expect(profile).toBeFocused();
    const original = page.viewportSize()!;
    for (const width of [320, 768, 1024, original.width]) {
      await page.setViewportSize({width, height:original.height});
      const tabs = page.getByRole("navigation",{name:"阅读工作区"});
      if (await tabs.isVisible()) await tabs.getByRole("button",{name:"资料"}).click();
      await expect(paper).toBeInViewport();
      expect(await paper.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      if (await tabs.isVisible()) await tabs.getByRole("button",{name:"对话"}).click();
    }
  }
  await welcome.getByRole("button",{name:"接着聊"}).click();
  await expect(composer).toHaveValue(/十亿个数[\s\S]+我的问题：[\s\S]*多猜几次/);
  await expect(composer).not.toHaveValue(new RegExp(FIRST_REPLY));
  await expect(page.locator("article.message.user")).toHaveCount(0);
  await welcome.getByRole("button",{name:"换一句"}).click();
  await expect(welcome).toContainText(FIRST_QUESTION);
  await expect(welcome).not.toContainText("十亿个数");
  await expect(composer).toHaveValue(/十亿个数/);
  await welcome.getByRole("button",{name:"先放一放"}).click();
  await page.getByRole("button",{name:"对话设置",exact:true}).click();
  await page.getByRole("button",{name:"纳西妲",exact:true}).click();
  await composer.fill("我有一个新想法。");
  await page.getByRole("button", { name: "打开资料与来源" }).click();
  await page.getByRole("tab", { name: "我的资料" }).click();
  const search = page.getByLabel("搜索资料标题");
  await search.fill("电影");
  await expect(page.getByRole("button", { name: "阅读正文" })).toHaveCount(0);
  await search.fill("直觉");
  await page.getByRole("button", { name: "阅读正文" }).click();
  const reader = page.getByRole("region", { name: "资料正文" });
  await expect(reader).toContainText(FIRST_REPLY);
  await expect(reader).toContainText("下次试试从十亿个数里猜数字。");
  await expect(paper.locator("[data-line='9'] > span").last()).toHaveText("下次试试从十亿个数里猜数字。");
  if (page.viewportSize()!.width > 1100) {
    await expect(page.locator(".session-sidebar .reading-library-document.is-current strong")).toHaveText("二分查找的直觉");
    await expect(page.locator(".chat-welcome h2")).toHaveText("想聊聊哪一段？");
    await expect(page.locator(".topbar-copy")).not.toHaveText(/伴读对话\s*伴读对话/);
  }
  await page.screenshot({ path: testInfo.outputPath("read.png"), animations: "disabled" });
  const mobileTab = page.getByRole("navigation", {name:"阅读工作区"}).getByRole("button",{name:"对话"});
  if (await mobileTab.isVisible()) await mobileTab.click();
  await page.getByRole("button",{name:"对话设置",exact:true}).click();
  await page.getByRole("button",{name:"大肥鱼",exact:true}).click();
  const greeting = page.getByRole("region",{name:"大肥鱼的开场"});
  await expect(greeting).toContainText("下次试试从十亿个数里猜数字。");
  await expect(greeting).not.toContainText(FIRST_REPLY);
  await greeting.getByRole("button",{name:"引用这句"}).click();
  await expect(composer).toHaveValue(/我有一个新想法。[\s\S]+下次试试从十亿个数里猜数字。/);
  await expect(composer).not.toHaveValue(new RegExp(FIRST_REPLY));
  await expect(page.locator("article.message.user")).toHaveCount(0);
  await composer.fill("我有一个新想法。");
  const readTab = page.getByRole("navigation",{name:"阅读工作区"}).getByRole("button",{name:"资料"});
  if (await readTab.isVisible()) await readTab.click();
  await reader.getByRole("button", { name: "接着讨论" }).click();
  await expect(composer).toHaveValue(/^我有一个新想法。.*我的批注.*十亿个数.*助手回答.*O\(log n\).*我的问题：$/s);
  await expect(page.locator("article.message.user")).toHaveCount(0);
});
