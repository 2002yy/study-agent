import { expect, test } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

test("panel widths can be dragged, restored and kept across reload without changing the draft", async ({ page }, testInfo) => {
  const session = makeLearningSession();
  const fixture = await installApiFixture(page, { session });
  const now = Date.now();
  const titles = [
    "二分查找的边界条件", "DeepSeek API 缓存命中与计费", "电影里的时间循环",
    "蔚蓝 · 第七章路线", "Java 并发练习", "Java 并发练习", "城市散步地图", "Docker 与 WSL 2 的文件性能",
  ];
  fixture.sessions = titles.map((title, index) => ({
    ...session.row, title,
    task_intent: ["learn", "research", "conversation", "quick_answer", "project_execution", "learn", "organize", "research"][index],
    session_id: index ? `history-${index}` : session.row.session_id,
    updated_at: new Date(now - (index < 3 ? 0 : index < 6 ? 2 : 10) * 86400000).toISOString(),
    preview: index === 4 ? "线程池与任务队列" : "共享库存的并发更新",
  }));
  await seedWorkspaceRecovery(page, session.row.session_id);
  const document = { document_id: "resize-sample", source_path: "ui-validation/resize.txt", title: "算法笔记", file_type: "txt", evidence_status: "active", chunks: 1 };
  await page.route("**/knowledge-base/documents", r => r.fulfill({ json: {
    index_exists: true, documents: [document], chunks: 1, retrievable_documents: 1, retrievable_chunks: 1,
  } }));
  await page.route("**/knowledge-base/documents/resize-sample/reading?*", r => r.fulfill({ json: {
    ...document, schema_version: "document-reading-v1", representation: "indexed_text", scope: "knowledge",
    revision_id: "ui-v1", content_hash: "sample", parser_version: "fixture", start_line: 1, end_line: 7, total_lines: 7,
    text: [
      "# 二分查找的边界条件", "在有序数组中找到第一个大于或等于目标值的位置。想清楚边界的含义，比记住每一步更重要。",
      "## 从一个例子开始", "假设数组为 [1, 3, 5, 5, 8]，目标值是 5。两个 5 都匹配，但我们想找到第一个。",
      "## 为什么保留中点？", "当 nums[mid] ≥ 5 时，中点可能就是答案。把右边界移到 mid，继续在左边寻找更早的匹配。",
      "如果每轮都能排除一半的候选位置，查找的时间复杂度就是 O(log n)。",
    ].join("\n"),
  } }));
  const openDocument = async () => {
    if (!(await page.getByLabel("管理阅读资料").filter({ visible: true }).isVisible())) await page.getByLabel("打开会话历史").click();
    await page.getByLabel("管理阅读资料").filter({ visible: true }).click();
    await page.getByRole("button", { name: "阅读正文", exact: true }).click();
    await expect(page.locator(".document-paper")).toBeVisible();
  };
  await page.goto("/");
  await expect(page.getByText("我们已经确认每轮会缩小搜索区间。", { exact: true })).toBeVisible();
  await openDocument();
  await expect(page.locator(".document-reader-footer, .document-reader-selection, .document-line-number")).toHaveCount(0);
  await expect(page.locator(".document-reader-title")).toContainText("长期资料 · resize.txt");
  await page.screenshot({path:testInfo.outputPath("paper.png"), animations:"disabled"});
  const sidebar = page.getByRole("separator", { name: "调整左侧导航宽度" });
  const reading = page.getByRole("separator", { name: "调整正文与对话宽度" });
  if (page.viewportSize()!.width <= 900) {
    await expect(sidebar).toBeHidden();
    await expect(reading).toBeHidden();
    await page.getByRole("navigation", { name: "阅读工作区" }).getByRole("button", { name: "对话", exact: true }).click();
    await expect(page.getByLabel("输入学习问题")).toBeVisible();
    expect(await noHorizontalOverflow(page)).toBe(true);
    return;
  }
  const width = async (selector: string) => (await page.locator(selector).boundingBox())!.width;
  const initialSidebar = await width(".session-sidebar");
  const list = page.locator(".session-sidebar .session-sidebar-list");
  await expect(list.locator(".session-sidebar-row")).toHaveCount(titles.length);
  await page.screenshot({path: testInfo.outputPath("history.png"), animations:"disabled"});
  const historyRow = list.locator(".session-sidebar-row").nth(1);
  const label = historyRow.locator("strong");
  const labelBox = await label.boundingBox();
  await historyRow.hover();
  expect(await label.boundingBox()).toEqual(labelBox);
  await expect(historyRow.locator(".session-sidebar-rename")).toHaveCSS("opacity", "1");
  await page.locator(".session-sidebar").screenshot({path: testInfo.outputPath("hover.png"), animations:"disabled"});
  await historyRow.locator(".session-sidebar-rename").click();
  await expect(historyRow.getByLabel("会话标题")).toHaveValue(titles[1]);
  await page.keyboard.press("Escape");
  await expect(label).toHaveText(titles[1]);
  await expect(list.locator(".session-repeat-preview")).toHaveCount(2);
  await page.getByLabel("输入学习问题").fill("调整宽度时保留这段草稿");
  const handle = (await sidebar.boundingBox())!;
  await page.mouse.move(handle.x + 6, handle.y + handle.height / 2);
  await page.mouse.down();
  await page.mouse.move(handle.x + 70, handle.y + handle.height / 2, { steps: 5 });
  await page.mouse.up();
  await expect.poll(() => width(".session-sidebar")).toBeCloseTo(initialSidebar + 64, 0);
  const savedSidebar = await width(".session-sidebar");
  const fold = page.locator(".sidebar-fold");
  await fold.click();
  await expect.poll(() => width(".session-sidebar")).toBe(64);
  await expect(page.locator(".app-shell")).toHaveCSS("transition-property", "grid-template-columns");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await fold.click();
  expect(await width(".session-sidebar")).toBeCloseTo(savedSidebar, 0);
  await expect(page.locator(".document-reader")).toHaveCSS("animation-name", "none");
  await expect(page.locator(".app-shell")).not.toHaveCSS("transition-property", "grid-template-columns");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const initialReading = await width(".document-reader");
  await reading.focus();
  await reading.press("ArrowLeft");
  await expect.poll(() => width(".document-reader")).toBeCloseTo(initialReading + 16, 0);
  const savedReading = await width(".document-reader");
  await expect(page.getByLabel("输入学习问题")).toHaveValue("调整宽度时保留这段草稿");
  await page.reload();
  await openDocument();
  await expect.poll(() => width(".session-sidebar")).toBeCloseTo(savedSidebar, 0);
  await expect.poll(() => width(".document-reader")).toBeCloseTo(savedReading, 0);
  await reading.press("End");
  expect(await width(".chat-column")).toBeGreaterThanOrEqual(359);
  await reading.press("Home");
  expect(await width(".document-reader")).toBeGreaterThanOrEqual(359);
  await page.setViewportSize({ width: 1101, height: 800 });
  await sidebar.press("End");
  expect(await width(".document-reader")).toBeGreaterThanOrEqual(359);
  expect(await width(".chat-column")).toBeGreaterThanOrEqual(359);
  expect(await noHorizontalOverflow(page)).toBe(true);
  await sidebar.press("Home");
  const brand = page.locator(".session-sidebar-header .workspace-sidebar-brand");
  expect(await brand.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  expect((await brand.locator("strong").boundingBox())!.height).toBeLessThan(26);
  await sidebar.dblclick();
  await reading.focus();
  await reading.press("Enter");
  await expect.poll(() => width(".session-sidebar")).toBeCloseTo(192, 0);
  expect(await page.evaluate(() => localStorage.getItem("study-agent:panel-width:sidebar:v1"))).toBeNull();
  expect(await page.evaluate(() => localStorage.getItem("study-agent:panel-width:reading:v1"))).toBeNull();
});
