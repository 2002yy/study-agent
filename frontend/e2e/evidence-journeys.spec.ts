import { expect, test, type Page } from "@playwright/test";

import {
  MATERIAL_CANDIDATE_TITLE,
  MATERIAL_FILE,
  MATERIAL_REPLY,
  MATERIAL_SELECTED_TITLE,
  RESEARCH_CANDIDATE_TITLE,
  RESEARCH_REPLY,
  RESEARCH_RUN_ID,
  RESEARCH_SELECTED_TITLE,
  SOURCE_CANDIDATE_TITLE,
  SOURCE_REPLY,
  SOURCE_SELECTED_TITLE,
  installEvidenceApiFixture,
  makeSourceCodeSession,
} from "./evidence-fixture";
import {
  noHorizontalOverflow,
  recordMetric,
  requiredComposerDecisions,
  visibleProductSurfaces,
} from "./journey-metrics";

const STORAGE_KEY = "study-agent-react-session";

async function seedWorkspaceOnce(
  page: Page,
  options: { sessionId?: string; webLookupRunId?: string } = {},
) {
  await page.addInitScript(
    ({ key, workspace }) => {
      if (window.localStorage.getItem(key)) return;
      window.localStorage.setItem(
        key,
        JSON.stringify({
          schemaVersion: 3,
          savedAt: new Date().toISOString(),
          workspace,
        }),
      );
    },
    {
      key: STORAGE_KEY,
      workspace: {
        singleChatSessionId: options.sessionId,
        lastSessionId: options.sessionId,
        webLookupRunId: options.webLookupRunId,
        ragEnabled: true,
        chatSettings: {
          selectedRole: "auto",
          selectedMode: "苏格拉底",
          selectedModel: "auto",
          relationshipMode: "standard",
          contextMode: "light",
        },
        ragSettings: {
          retrievalMode: "hybrid",
          topK: 5,
          chatTopK: 3,
          minScore: 0.01,
        },
      },
    },
  );
}

async function installUploadRunRestoreFixture(page: Page) {
  await page.route("**/rag-runs/rag-upload-browser", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "rag-upload-browser",
        kind: "upload",
        status: "completed",
        request: { file_count: 1 },
        result: {
          documents: 1,
          chunks: 2,
          index_version: 2,
          stages: [
            { name: "parse", status: "completed" },
            { name: "index", status: "completed" },
          ],
        },
        error: "",
        index_version: 2,
        version: 1,
        created_at: "2026-07-27T10:00:00Z",
        updated_at: "2026-07-27T10:00:00Z",
        completed_at: "2026-07-27T10:00:00Z",
      }),
    });
  });
}

async function openEvidence(page: Page) {
  const toggle = page.getByRole("button", { name: /证据轨迹/ }).last();
  await expect(toggle).toBeVisible();
  await toggle.click();
  // The seeded evidence is selected, not a claim-binder verified citation.
  return page.getByRole("region", { name: "已读取或已选中但未引用" });
}

test("uploaded material becomes a learning choice with adopted local evidence", async ({ page }, testInfo) => {
  const fixture = await installEvidenceApiFixture(page);
  await installUploadRunRestoreFixture(page);
  await page.goto("/");

  let requiredClicks = 0;
  let requiredDecisions = 0;
  const chooserPromise = page.waitForEvent("filechooser");
  requiredClicks += 1;
  if (!(await page.getByLabel("上传学习资料").filter({visible:true}).isVisible())) await page.getByLabel("打开会话历史").click();
  await page.getByLabel("上传学习资料").filter({visible:true}).click();
  const chooser = await chooserPromise;
  await chooser.setFiles({
    name: MATERIAL_FILE,
    mimeType: "text/markdown",
    buffer: Buffer.from("# 二分查找\n每轮把候选区间缩小一半。"),
  });

  await expect(page.getByText("资料已准备好", { exact: true })).toBeVisible();
  await expect(page.getByText(/已索引 1 个文档、2 个片段/)).toBeVisible();
  expect(fixture.uploaded).toBe(true);

  requiredClicks += 1;
  requiredDecisions += 1;
  await page.getByRole("button", { name: "开始系统学习" }).click();
  const composer = page.getByLabel("输入学习问题");
  await expect(composer).toHaveValue(/请基于刚上传的资料开始系统学习/);
  expect(await requiredComposerDecisions(page)).toBe(0);
  await composer.press("Enter");
  await expect(page.getByText(MATERIAL_REPLY, { exact: true })).toBeVisible();

  requiredClicks += 1;
  const adopted = await openEvidence(page);
  await expect(adopted.getByText(MATERIAL_SELECTED_TITLE, { exact: true })).toBeVisible();
  await expect(page.getByText(MATERIAL_CANDIDATE_TITLE, { exact: true })).toHaveCount(0);

  await page.waitForTimeout(350);
  await page.reload();
  await expect(page.getByText(MATERIAL_REPLY, { exact: true })).toBeVisible();
  const restoredAdopted = await openEvidence(page);
  await expect(
    restoredAdopted.getByText(MATERIAL_SELECTED_TITLE, { exact: true }),
  ).toBeVisible();

  expect(fixture.base.chatAttempts).toBe(1);
  expect(fixture.base.unexpectedApiPaths).toEqual([]);
  await recordMetric(testInfo, {
    journey: "material_learning_evidence",
    project: testInfo.project.name,
    viewport: page.viewportSize(),
    required_clicks: requiredClicks,
    required_decisions: requiredDecisions,
    product_surfaces: await visibleProductSurfaces(page),
    recovery_clicks: 0,
    has_actionable_failure: false,
    keyboard_only: false,
    refresh_restore: true,
    no_horizontal_overflow: await noHorizontalOverflow(page),
  });
});

test("failed web research recovers in chat and grounds the next answer", async ({ page }, testInfo) => {
  const fixture = await installEvidenceApiFixture(page);
  await seedWorkspaceOnce(page, { webLookupRunId: RESEARCH_RUN_ID });
  await page.goto("/");

  const failedStatus = page.getByRole("status").filter({ hasText: "研究失败" });
  await expect(failedStatus).toBeVisible();
  await expect(failedStatus).toContainText(
    "联网研究工具链未完成；未把未经校验的结果当成结论。",
  );
  await expect(page.getByText(/provider timeout/)).toHaveCount(0);
  const retry = page.getByRole("button", { name: "重试研究" });
  await expect(retry).toBeVisible();
  await retry.click();

  await expect(page.getByText("联网研究已恢复", { exact: true })).toBeVisible();
  await expect(page.getByText("恢复结果已设为下一轮聊天资料。", { exact: true })).toBeVisible();

  const composer = page.getByLabel("输入学习问题");
  await composer.fill("基于恢复的研究资料解释依赖注入边界");
  await composer.press("Enter");
  await expect(page.getByText(RESEARCH_REPLY, { exact: true })).toBeVisible();

  const adopted = await openEvidence(page);
  await expect(adopted.getByText(RESEARCH_SELECTED_TITLE, { exact: true })).toBeVisible();
  await expect(page.getByText(RESEARCH_CANDIDATE_TITLE, { exact: true })).toHaveCount(0);
  expect(fixture.chatPayloads.at(-1)?.web_context_run_id).toBe(RESEARCH_RUN_ID);

  await page.waitForTimeout(350);
  await page.reload();
  await expect(page.getByText(RESEARCH_REPLY, { exact: true })).toBeVisible();
  await expect(page.getByText("联网研究已恢复", { exact: true })).toHaveCount(0);
  await expect(
    page.getByText("恢复结果已设为下一轮聊天资料。", { exact: true }),
  ).toHaveCount(0);
  const restoredAdopted = await openEvidence(page);
  await expect(
    restoredAdopted.getByText(RESEARCH_SELECTED_TITLE, { exact: true }),
  ).toBeVisible();

  expect(fixture.base.chatAttempts).toBe(1);
  expect(fixture.base.unexpectedApiPaths).toEqual([]);
  await recordMetric(testInfo, {
    journey: "web_research_recovery_evidence",
    project: testInfo.project.name,
    viewport: page.viewportSize(),
    required_clicks: 2,
    required_decisions: 0,
    product_surfaces: await visibleProductSurfaces(page),
    recovery_clicks: 1,
    has_actionable_failure: true,
    keyboard_only: false,
    refresh_restore: true,
    no_horizontal_overflow: await noHorizontalOverflow(page),
  });
});

test("source-code evidence remains inside the learning goal", async ({ page }, testInfo) => {
  const session = makeSourceCodeSession();
  const fixture = await installEvidenceApiFixture(page, { sourceSession: session });
  await seedWorkspaceOnce(page, { sessionId: session.row.session_id });
  await page.goto("/");

  await page.getByText("本会话学习上下文", {exact:true}).click();
  const restoreCard = page.getByRole("region", { name: "继续当前任务" });
  await expect(
    restoreCard.getByRole("heading", { name: "通过 FastAPI 源码理解依赖注入调用链" }),
  ).toBeVisible();
  await expect(
    restoreCard.getByText("用自己的话解释一次依赖解析调用链", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText(SOURCE_REPLY, { exact: true })).toBeVisible();

  const menuText = await page.locator(".workspace-menu-popover").textContent();
  expect(menuText).not.toContain("GitHub");

  const adopted = await openEvidence(page);
  await expect(adopted.getByText(SOURCE_SELECTED_TITLE, { exact: true })).toBeVisible();
  await expect(page.getByText(SOURCE_CANDIDATE_TITLE, { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: /证据轨迹/ }).last().click();

  await expect(
    restoreCard.getByRole("heading", { name: "通过 FastAPI 源码理解依赖注入调用链" }),
  ).toBeVisible();
  await expect(
    restoreCard.getByText("用自己的话解释一次依赖解析调用链", { exact: true }),
  ).toBeVisible();

  await page.reload();
  await expect(page.getByText(SOURCE_REPLY, { exact: true })).toBeVisible();
  const restoredAdopted = await openEvidence(page);
  await expect(
    restoredAdopted.getByText(SOURCE_SELECTED_TITLE, { exact: true }),
  ).toBeVisible();

  expect(fixture.base.unexpectedApiPaths).toEqual([]);
  await recordMetric(testInfo, {
    journey: "source_code_learning_evidence",
    project: testInfo.project.name,
    viewport: page.viewportSize(),
    required_clicks: 2,
    required_decisions: 0,
    product_surfaces: await visibleProductSurfaces(page),
    recovery_clicks: 0,
    has_actionable_failure: false,
    keyboard_only: false,
    refresh_restore: true,
    no_horizontal_overflow: await noHorizontalOverflow(page),
  });
});

async function openReadingExample(page: Page) {
  const fixture = await installEvidenceApiFixture(page);
  await seedWorkspaceOnce(page, { webLookupRunId: RESEARCH_RUN_ID });
  const url = "https://fastapi.tiangolo.com/tutorial/dependencies/";
  const text = ["# 依赖注入的边界", "框架负责调用依赖函数。路由只声明它需要的对象，不必自己创建或释放它们。",
    "假设你在做一间线上书店。每次查询库存前，都要先确认用户身份，再建立数据库连接。",
    "## 哪一层负责什么？",
    "身份校验和连接管理可以交给框架调度。库存是否充足、能不能下单，则由业务代码判断。把两类职责分开，就能分别测试它们。",
    "## 一个简单的判断方法",
    "如果把 HTTP 接口换成命令行工具，这条规则是否仍然成立？如果答案是肯定的，它往往就属于业务层。",
    "## 试着换一个入口",
    "读者在手机上取消订单，客服也可以在后台执行同一操作。两个入口不需要各自实现一套退款规则，只需调用同一个服务。",
    "测试时，可以直接传入一份临时订单，不必启动服务器。这样更容易看出，失败的是业务判断，还是接口接收的数据格式。",
    "长段落开始。" + "路由声明需要什么，框架负责提供。".repeat(240) + "长段落末尾。",
    "屏幕外的内容不应带入"].join("\n");
  await page.route("**/sources/reading?*", async route => {
    expect(new URL(route.request().url()).searchParams.get("url")).toBe(url);
    await route.fulfill({ json: {
      schema_version:"document-reading-v1", representation:"saved_web_text", scope:"web",
      document_id:"saved", revision_id:"rev", title:"依赖注入", file_type:"web",
      source_path:url, evidence_status:"active", start_line:1, end_line:12, total_lines:12, text,
    } });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "重试研究" }).click();
  await expect(page.getByText("联网研究已恢复", { exact: true })).toBeVisible();
  const composer = page.getByLabel("输入学习问题");
  await composer.fill("解释依赖注入");
  await composer.press("Enter");
  await page.getByRole("button", { name: "边读边聊" }).click();
  const body = page.getByLabel("可滚动资料正文");
  await expect(body).toContainText("框架负责调用依赖函数。");
  return { fixture, url, body, composer };
}

test("following a saved page samples on demand and stops when dismissed", async ({page}, testInfo) => {
  const { body, composer, url } = await openReadingExample(page);
  const toggle = page.getByRole("switch", { name: "跟随阅读" });
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  await expect(body).toHaveCSS("background-color", "rgb(255, 255, 255)");
  const requests: string[] = [];
  page.on("request", req => { if (req.url().endsWith("/chat/stream")) requests.push(req.url()); });
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await expect(toggle.locator("i")).toHaveCSS("background-color", "rgb(49, 117, 92)");
  await page.screenshot({path:testInfo.outputPath("reader-white.png"), animations: "disabled"});
  if (page.viewportSize()!.width > 1100) {
    const sidebar = page.locator(".session-sidebar");
    const learning = page.locator(".split-learning > summary");
    await learning.click();
    await expect(page.locator(".split-learning-panel")).toBeVisible();
    await learning.press("Escape");
    await expect(page.locator(".split-learning-panel")).toBeHidden();
    const original = (await sidebar.boundingBox())!.width;
    await page.getByRole("button", {name:"收起侧栏"}).click();
    await expect(sidebar).toHaveCSS("width","64px");
    await expect(page.getByRole("button", { name:"新会话", exact:true })).toBeVisible();
    await expect(page.getByRole("button", { name:"管理阅读资料" })).toBeVisible();
    await expect(page.locator(".panel-resize-sidebar")).toBeHidden();
    await page.screenshot({path:testInfo.outputPath("reader-collapsed.png"), animations:"disabled"});
    const profile = sidebar.locator(".workspace-menu-trigger");
    await profile.click();
    await expect(sidebar.getByRole("menuitem", { name: /设置/ }).first()).toBeInViewport();
    await profile.press("Escape");
    await page.getByRole("button", {name:"展开侧栏"}).click();
    await expect.poll(async () => (await sidebar.boundingBox())!.width).toBe(original);
    await expect(toggle).toHaveAttribute("aria-checked","true");
  }
  await page.getByRole("button",{name:"阅读选项"}).click();
  await page.getByRole("combobox", { name: "阅读字号", exact: true }).selectOption("18");
  await expect(page.locator(".document-paper")).toHaveCSS("font-size", "18px");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "去提问" }).click();
  await page.getByRole("button", { name: "停止跟随阅读" }).click();
  await expect(page.locator(".follow-indicator")).toHaveCount(0);
  if (!(await body.isVisible())) await page.getByRole("button", { name: "资料", exact: true }).click();
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  await toggle.click();
  const progress = page.getByRole("progressbar",{name:"本段阅读进度"});
  await expect(progress).toBeVisible();
  for (const fraction of [0.1, 0.7, 0.5]) {
    await body.evaluate((element, y) => { element.scrollTop = element.scrollHeight * y; }, fraction);
    const expected = await body.evaluate(el => el.scrollTop / (el.scrollHeight - el.clientHeight));
    await expect.poll(() => progress.evaluate(el => (el as HTMLProgressElement).value)).toBeCloseTo(expected,2);
  }
  if (!(await composer.isVisible())) await page.getByRole("button", {name:"对话",exact:true}).click();
  expect(requests).toHaveLength(0);
  await composer.fill("刚看到的这句话怎么理解？");
  const submitted = page.waitForRequest(req => req.url().endsWith("/chat/stream"));
  await composer.press("Enter");
  const question = (await submitted).postDataJSON().user_input;
  expect(question).toContain(url);
  expect(question).toContain("路由声明");
  expect(question).not.toMatch(/长段落开始|长段落末尾|屏幕外的内容|线上书店/);
  expect(requests).toHaveLength(1);
});

test("read along only sends the chosen screen after explicit submission", async ({ page }, testInfo) => {
  const { fixture, url, body, composer } = await openReadingExample(page);
  await page.getByRole("button", { name: "问这一屏" }).click();
  const chip = page.locator(".reading-passage");
  await expect(chip).toBeVisible();
  await expect(chip).not.toContainText("长段落末尾");
  await page.getByRole("button", { name: "移除网页摘录" }).click();
  if (!(await body.isVisible())) await page.getByRole("button", { name: "资料", exact: true }).click();
  await body.evaluate(element => { element.scrollTop = element.scrollHeight / 2; });
  await page.getByRole("button", { name: "问这一屏" }).click();
  await expect(chip).toContainText("路由声明");
  await expect(chip).not.toContainText("长段落开始");
  expect(fixture.chatPayloads).toHaveLength(1);
  await composer.fill("这个边界为什么这样划分？");
  await page.screenshot({path:testInfo.outputPath("read-along.png")});
  const submitted = page.waitForRequest(req => req.method() === "POST" && req.postData()?.includes("这个边界为什么") === true);
  await composer.press("Enter");
  const question = (await submitted).postDataJSON().user_input;
  expect(question).toContain(url);
  expect(question).toContain("路由声明");
  expect(question).not.toMatch(/长段落开始|长段落末尾|屏幕外的内容/);
  await expect(page.locator(".sent-passage summary")).toHaveText("网页摘录");
  await expect(page.locator(".sent-passage div")).not.toBeVisible();
});
