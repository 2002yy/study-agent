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

test("side reader quotes articles and local video time without sending or uploading", async ({page}, info) => {
  const session = makeLearningSession();
  const fixture = await installApiFixture(page, { session });
  await seedWorkspaceRecovery(page, session.row.session_id);
  const posts: string[] = [];
  page.on("request", req => { if (req.method() === "POST") posts.push(req.url()); });
  await page.goto("/");
  const draft = page.getByLabel("输入学习问题");
  await draft.fill("保留我的问题");
  const launcher = page.getByRole("button", {name:"边看边聊", exact:true}).filter({visible:true});
  if (!await launcher.isVisible()) await page.getByLabel("打开会话历史").click();
  await launcher.click();
  const reader = page.getByRole("region", {name:"边看边聊工作区"});
  await expect(reader).toBeVisible();
  await page.screenshot({path:info.outputPath("side-start.png"), animations:"disabled"});
  const mobile = page.viewportSize()!.width <= 900;
  if (!mobile) {
    expect((await reader.boundingBox())!.x).toBeGreaterThan((await draft.boundingBox())!.x);
    await reader.getByLabel("专注查看").click();
    await expect(draft).not.toBeVisible();
    await reader.getByLabel("恢复并排").click();
  }
  const paragraph = "每次比较后，查找范围至少缩小一半。";
  await reader.getByLabel("粘贴文章").fill("二分查找的前提是序列有序。\n" + paragraph + "\n即使遇到了目标值，寻找左边界时也需要继续向左查找。");
  await reader.getByText("开始阅读").click();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({path:info.outputPath("article.png")});
  const line = reader.getByText(paragraph, {exact:true});
  await line.evaluate(el => window.getSelection()!.selectAllChildren(el));
  await line.dispatchEvent("pointerup");
  await reader.getByText("引用到草稿").click();
  await expect(draft).toBeVisible();
  expect(await draft.inputValue()).toContain("保留我的问题");
  expect(await draft.inputValue()).toContain("> " + paragraph);
  if (mobile) await page.getByRole("navigation", {name:"阅读工作区"}).getByText("资料").click();
  await reader.getByText("编辑", {exact:true}).click();
  // A synthetic, silent browser recording exercises local decoding without a network fixture.
  const bytes = await page.evaluate(async () => {
    const canvas = document.createElement("canvas");
    canvas.width = 480; canvas.height = 270;
    const ctx = canvas.getContext("2d")!;
    const stream = canvas.captureStream(15);
    const recorder = new MediaRecorder(stream, {mimeType: "video/webm"});
    const data = new Promise<Blob>(resolve => recorder.ondataavailable = event => resolve(event.data));
    recorder.start();
    const start = performance.now();
    while (performance.now() - start < 1600) {
      ctx.fillStyle = "#183b40"; ctx.fillRect(0,0,480,270);
      ctx.fillStyle = "#c5fff1"; ctx.font = "24px sans-serif";
      ctx.fillText("二分查找    1  ·  3  ·  5  ·  8", 70, 135);
      await new Promise(requestAnimationFrame);
    }
    recorder.stop();
    stream.getTracks().forEach(track => track.stop());
    return Array.from(new Uint8Array(await (await data).arrayBuffer()));
  });
  await reader.getByLabel("选择本地视频").setInputFiles({name:"查找示例.webm",mimeType:"video/webm",buffer:Buffer.from(bytes)});
  const video = reader.locator("video");
  await expect(video).toHaveAttribute("src", /^blob:/);
  await video.evaluate(async (el: HTMLVideoElement) => { await el.play(); });
  await expect.poll(() => video.evaluate((el: HTMLVideoElement) => el.currentTime)).toBeGreaterThan(1);
  await video.evaluate((el: HTMLVideoElement) => el.pause());
  await page.screenshot({path:info.outputPath("video.png")});
  await reader.getByText("引用当前时间").click();
  expect(await draft.inputValue()).toContain("视频 0:01");
  expect(await draft.inputValue()).not.toContain("查找示例.webm");
  expect(fixture.chatAttempts).toBe(0);
  expect(posts.filter(url => /upload|attachment|messages/.test(url))).toEqual([]);
  if (mobile) await page.getByRole("navigation", {name:"阅读工作区"}).getByText("资料").click();
  await reader.getByLabel("关闭边看边聊").click();
  await expect(video).toHaveCount(0);
  // A normal media GET may play without CORS headers. No frame is read.
  const direct = "https://media.example.org/test.webm";
  const requests: string[] = [];
  await page.route(direct, route => {
    requests.push(route.request().url());
    return route.fulfill({contentType:"video/webm", body:Buffer.from(bytes)});
  });
  if (!await launcher.isVisible()) await page.getByLabel("打开会话历史").click();
  await launcher.click();
  await reader.getByLabel("网页或视频链接").fill(direct);
  await reader.getByRole("button", {name:"打开", exact:true}).click();
  await expect(reader.getByText(/Cookie/)).toBeVisible();
  expect(requests).toEqual([]);
  await reader.getByText("在此加载视频").click();
  await expect(video).toHaveAttribute("src", direct);
  await expect(video).toHaveJSProperty("crossOrigin", null);
  await video.evaluate(async (el: HTMLVideoElement) => { await el.play(); el.pause(); });
  expect(requests[0]).toBe(direct);
  await reader.getByLabel("关闭边看边聊").click();
  expect(await noHorizontalOverflow(page)).toBe(true);
});

test("answer links use the right pane with consent for every site and player", async ({page}) => {
  const session = makeLearningSession();
  const answer = "[阅读原文](https://example.org/read) 或 [回看视频](https://www.bilibili.com/video/BV1Va4y167wd?p=2&t=12&extra=discard)";
  session.detail.messages[1].content = session.detail.turns[0].assistant_message = answer;
  await installApiFixture(page,{session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  const requests: string[] = [];
  await page.route(/^https:\/\/(example\.org|player\.bilibili\.com)\//, route => {
    requests.push(route.request().url());
    return route.fulfill({contentType:"text/html; charset=utf-8", body:"<p>测试站内容</p>"});
  });
  await page.goto("/");
  const pane = page.getByRole("region",{name:"边看边聊工作区"});
  await page.getByRole("link",{name:"阅读原文"}).click();
  await expect(pane).toBeVisible();
  expect(requests).toEqual([]);
  await pane.getByText("在此加载网页").click();
  await expect(pane.locator("iframe")).toHaveAttribute("sandbox","");
  await expect(pane.frameLocator("iframe").getByText("测试站内容")).toBeVisible();
  await pane.getByLabel("关闭边看边聊").click();
  await page.getByRole("link",{name:"回看视频"}).click();
  await expect(pane.getByText("在此加载视频")).toBeVisible();
  expect(requests).toEqual(["https://example.org/read"]);
  await pane.getByText("在此加载视频").click();
  await expect(pane.frameLocator("iframe").getByText("测试站内容")).toBeVisible();
  expect(requests[1]).toBe("https://player.bilibili.com/player.html?bvid=BV1Va4y167wd&autoplay=0&danmaku=0&p=2&t=12");
  await pane.getByLabel("关闭边看边聊").click();
  await expect(pane).toHaveCount(0);
});
