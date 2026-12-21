import { expect, test } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

test("separate reading and chat panels keep the draft, evidence and focus controls usable", async ({ page }, testInfo) => {
  const session = makeLearningSession();
  await installApiFixture(page, { session });
  await seedWorkspaceRecovery(page, session.row.session_id);
  const document = { document_id: "panel-sample", source_path: "ui-validation/panels.txt", title: "面板验收样例", file_type: "txt", evidence_status: "active", chunks: 1 };
  await page.route("**/knowledge-base/documents", route => route.fulfill({ json: {
    index_exists: true, documents: [document], chunks: 1, retrievable_documents: 1, retrievable_chunks: 1,
  } }));
  const reads: number[] = [];
  await page.route("**/knowledge-base/documents/panel-sample/reading?*", route => {
    const params = new URL(route.request().url()).searchParams;
    const start = Number(params.get("start_line"));
    if (reads.length) expect(params.get("expected_revision")).toBe("ui-v1");
    reads.push(start);
    const end = Math.min(start + 99, 115);
    const lines = Array.from({ length: end - start + 1 }, (_, i) => `第 ${start + i} 行，阅读正文时也可以继续对话。`);
    return route.fulfill({ json: {
      ...document, schema_version: "document-reading-v1", representation: "indexed_text", scope: "knowledge",
      revision_id: "ui-v1", content_hash: "sample", parser_version: "fixture", start_line: start, end_line: end, total_lines: 115,
      text: lines.join("\n"),
    } });
  });
  await page.goto("/");
  await expect(page.getByText("我们已经确认每轮会缩小搜索区间。", { exact: true })).toBeVisible();
  const draft = page.locator(".composer textarea");
  await draft.fill("保留我正在写的问题");
  if (!(await page.getByLabel("管理阅读资料").filter({ visible: true }).isVisible())) await page.getByLabel("打开会话历史").click();
  await page.getByLabel("管理阅读资料").filter({ visible: true }).click();
  await page.getByRole("button", { name: "阅读正文", exact: true }).click();
  await expect(page.locator(".document-paper")).toBeVisible();
  const options = page.getByRole("button", {name:"阅读选项"});
  const footer = page.locator(".document-reader-footer");
  await expect(footer).toContainText("第 1–100 行 · 共 115 行");
  await expect(page.locator(".document-line-number")).toHaveCount(0);
  await options.click();
  const jump = page.getByRole("spinbutton", {name:"跳转到正文行号"});
  await jump.fill("32");
  await page.getByRole("button", {name:"跳转",exact:true}).click();
  await expect(page.locator('[data-line="32"]')).toBeFocused();
  await expect(jump).toBeHidden();
  await options.click();
  await page.getByRole("button", {name:"显示行号"}).click();
  await expect(page.locator('[data-line="32"] .document-line-number')).toHaveText("32");
  expect(reads).toEqual([1]);
  await page.getByRole("button", {name:"下一段正文"}).click();
  await expect(footer).toContainText("第 101–115 行");
  await expect(page.getByRole("button", {name:"下一段正文"})).toBeDisabled();
  await options.click();
  await page.screenshot({path:testInfo.outputPath("reading-tools.png"),animations:"disabled"});
  await jump.fill("6");
  await jump.press("Enter");
  await expect(footer).toContainText("第 6–105 行");
  await page.getByRole("button", {name:"上一段正文"}).click();
  await expect(footer).toContainText("第 1–100 行");
  expect(reads).toEqual([1,101,6,1]);
  const paragraph = page.locator('[data-line="2"] span:last-child');
  await paragraph.evaluate(node => window.getSelection()?.selectAllChildren(node));
  await paragraph.dispatchEvent("mouseup");
  await expect(page.getByText("已选第 2 行", {exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"解释选中文字"})).toBeEnabled();
  await expect(footer).toBeHidden();
  await page.getByRole("button",{name:"取消正文选段"}).click();
  await expect(footer).toBeVisible();
  expect(await noHorizontalOverflow(page)).toBe(true);
  if (page.viewportSize()!.width > 900) {
    const reader = (await page.locator(".document-reader").boundingBox())!;
    const chat = (await page.locator(".chat-column").boundingBox())!;
    // A+C keeps the answer on the left and the source on the right.
    expect(reader.x).toBeGreaterThanOrEqual(chat.x + chat.width - 1);
    await page.getByRole("button", { name: "专注", exact: true }).click();
    await expect(page.locator(".chat-column")).toBeHidden();
    await page.getByRole("button", { name: "恢复并排", exact: true }).click();
  } else {
    await page.getByRole("navigation", { name: "阅读工作区" }).getByRole("button", { name: "对话", exact: true }).click();
  }
  await expect(draft).toHaveValue("保留我正在写的问题");
  const answer = page.locator(".message.assistant");
  await expect(answer.locator(".message-bubble")).toContainText("我们已经确认每轮会缩小搜索区间。");
  await expect(answer.getByRole("button", { name: "复制回答正文" })).toBeVisible();
  await expect(answer.locator(".message-bubble .evidence-trail")).toHaveCount(0);
  await answer.getByRole("button", { name: "证据轨迹" }).click();
  expect(await noHorizontalOverflow(page)).toBe(true);
});
