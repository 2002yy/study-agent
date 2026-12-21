import { expect, test } from "@playwright/test";
import { FIRST_REPLY, installApiFixture } from "./api-fixture";
import { mkdirSync } from "node:fs";
import { join } from "node:path";

for (const [role, label] of [["march7", "三月七"], ["keqing", "刻晴"], ["nahida", "纳西妲"], ["firefly", "流萤"], ["dafeiyu", "大肥鱼"]]) {
  test(`internal conversation setting sends the selected ${label} role without covering input`, async ({ page }, info) => {
    await installApiFixture(page);
    await page.goto("/");
    const input = page.getByLabel("输入学习问题");
    await input.fill("保留的学习问题");
    const toggle = page.getByRole("button", { name: "对话设置", exact: true });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(toggle).toHaveAttribute("title", "对话设置 · 选择角色");
    await toggle.click();
    const settings = page.getByRole("region", { name: "对话角色设置" });
    await expect(settings.getByRole("group", { name: "选择对话角色" }).getByRole("button")).toHaveCount(5);
    await expect(input).toHaveValue("保留的学习问题");
    await expect(input).toBeInViewport();
    await expect(page.getByRole("button", { name: "发送", exact: true })).toBeInViewport();
    const panelBox = await settings.boundingBox();
    const inputBox = await input.boundingBox();
    expect(panelBox!.y + panelBox!.height).toBeLessThanOrEqual(inputBox!.y);
    const options = settings.getByRole("group", {name:"选择对话角色"});
    expect(await options.locator("button").evaluateAll(items => new Set(items.map(el => el.getBoundingClientRect().top)).size)).toBe(1);
    expect(panelBox!.height).toBeLessThan(200);
    for (const image of await settings.locator("img").all()) {
      await expect.poll(() => image.evaluate(img => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
    }
    if (role === "nahida" && process.env.UI_EVIDENCE_DIR) {
      mkdirSync(process.env.UI_EVIDENCE_DIR, { recursive: true });
      await page.screenshot({ path: join(process.env.UI_EVIDENCE_DIR, `${info.project.name}-roles.png`) });
    }
    await settings.getByRole("button", { name: label, exact: true }).click();
    await expect(settings).toHaveCount(0);
    await expect(input).toBeFocused();
    await expect(toggle).toHaveText(label);
    await expect(toggle.locator("img")).toHaveAttribute("src", "/assets/avatars/" + role + ".png");
    const composer = page.locator(".composer-main");
    const initialWidth = (await composer.boundingBox())!.width;
    const request = page.waitForRequest(request => request.method() === "POST" && /\/chat(?:\/stream)?$/.test(new URL(request.url()).pathname));
    await input.press("Enter");
    expect((await request).postDataJSON()).toMatchObject({ selected_role: role, user_input: "保留的学习问题" });
    await expect(page.getByText(FIRST_REPLY, { exact: true })).toBeVisible();
    await expect.poll(async () => (await composer.boundingBox())!.width).toBe(initialWidth);
  });
}

test("fish reacts to the finished answer without changing the text", async ({page}, info) => {
  const reply = "哦，是我看岔了——那个按钮写的是预约，还不能下载。";
  const options = { reply };
  await installApiFixture(page, options);
  await page.goto("/");
  await page.getByRole("button", {name:"对话设置", exact:true}).click();
  await page.getByRole("button", {name:"大肥鱼", exact:true}).click();
  const input = page.getByLabel("输入学习问题");
  await input.fill("你再看看，这游戏能下载了吗？");
  const sprite = page.waitForResponse(r => r.url().endsWith("/assets/avatars/dafeiyu_moods.png"));
  await input.press("Enter");
  const message = page.getByRole("article", {name:"大肥鱼的消息"});
  await expect(message.getByText(reply, {exact:true})).toBeVisible();
  await expect(message.locator(".avatar .fish-face")).toHaveAttribute("data-mood", "sheepish");
  expect((await sprite).ok()).toBeTruthy();
  await page.evaluate(async () => {
    const image = new Image();
    image.src = "/assets/avatars/dafeiyu_moods.png";
    await image.decode();
  });
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-correction.png")});
  options.reply = "我看岔了，现在还不能下载。";
  await input.fill("帮我写一句回复给朋友。");
  await input.press("Enter");
  await expect(message.nth(1).getByText(options.reply, {exact:true})).toBeVisible();
  await expect(message.nth(1).locator(".fish-face")).toHaveCount(0);
  await expect(message.first().locator(".fish-face")).toHaveAttribute("data-mood", "sheepish");
});

test("a playful observation keeps its own face after an uncertain follow-up", async ({page}, info) => {
  const options = {reply: "冠军拍下的不是领奖台，而是那些正把他框进镜头的人——镜头对调，主角和观众的身份瞬间互换。"};
  await installApiFixture(page, options);
  await page.goto("/");
  await page.getByRole("button", {name:"对话设置", exact:true}).click();
  await page.getByRole("button", {name:"大肥鱼", exact:true}).click();
  const input = page.getByLabel("输入学习问题");
  const messages = page.getByRole("article", {name:"大肥鱼的消息"});
  await input.fill("图里所有人都在给冠军拍照，唯独冠军举起相机拍观众。说说你发现的有趣细节，一句话。");
  await input.press("Enter");
  await expect(messages.first().getByText(options.reply, {exact:true})).toBeVisible();
  const face = messages.first().locator(".fish-face");
  await expect(face).toHaveAttribute("data-mood", "discovery");
  await face.evaluate(async node => {
    const image = new Image();
    image.src = getComputedStyle(node).backgroundImage.slice(5, -2);
    await image.decode();
  });
  options.reply = "看不清，也许是两个人的位置对调了。";
  await input.fill("另一张照片有什么有趣的细节？");
  await input.press("Enter");
  await expect(messages.nth(1).getByText(options.reply, {exact:true})).toBeVisible();
  await expect(messages.nth(1).locator(".fish-face")).toHaveCount(0);
  await expect(face).toHaveAttribute("data-mood", "discovery");
  if (process.env.UI_EVIDENCE_DIR) {
    await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-observation.png")});
  }
});

test("a direct reply uses just the visible starter, never saving it as a chat turn", async ({page}, info) => {
  const fixture = {reply: "那瓶药水都快熬成传家宝了。"};
  await installApiFixture(page, fixture);
  await page.goto("/");
  await page.getByRole("button", {name:"对话设置", exact:true}).click();
  await page.getByRole("button", {name:"大肥鱼", exact:true}).click();
  const hello = page.getByRole("region", {name:"大肥鱼的开场"});
  for (let i = 0; i < 3; i++) await hello.getByRole("button", {name:"换个话题"}).click();
  const line = await hello.locator("h2").innerText();
  expect(line).toContain("药水");
  const input = page.getByLabel("输入学习问题");
  await input.fill("哈哈哈我就是");
  const currentViewport = page.viewportSize()!;
  const hint = page.getByText("回复大肥鱼 · 舍不得用的药水");
  await expect(hint).toBeInViewport();
  await hint.click();
  await expect(page.getByText("这句开场白只随本次回复发送。", {exact:false})).toBeVisible();
  await hint.click();
  for (const width of [320, currentViewport.width]) {
    await page.setViewportSize({width, height:currentViewport.height});
    await expect(input).toBeInViewport();
    await expect(page.getByRole("button", {name:"发送",exact:true})).toBeInViewport({ratio:1});
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
  await expect(page.getByRole("button", {name:"发送",exact:true})).toBeInViewport();
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-direct.png")});
  const send = async () => {
    const req = page.waitForRequest(r => r.method() === "POST" && new URL(r.url()).pathname === "/chat/stream");
    await input.press("Enter");
    await expect(page.getByText(fixture.reply, {exact:true})).toBeVisible();
    return (await req).postDataJSON();
  };
  const first = await send();
  expect(first.user_input).toBe("哈哈哈我就是");
  expect(first.chat_history).toEqual([{role:"assistant", avatarRole:"dafeiyu", content:line}]);
  expect(first.conversation_instruction).not.toContain(line);
  await expect(page.getByRole("article", {name:"大肥鱼的消息"})).toHaveCount(1);
  const priorReply = fixture.reply;
  fixture.reply = "那还得给第二阶段留一瓶。";
  await input.fill("万一后面还有隐藏 Boss 呢？");
  const next = await send();
  expect(next.chat_history.map((m:{content:string}) => m.content)).toEqual(["哈哈哈我就是",priorReply]);
  const recall = page.getByRole("button", {name:"接上开场"});
  await input.fill("其实我没用过。");
  await recall.click();
  const chip = page.locator(".message-reply");
  await expect(chip).toContainText(line);
  await expect(input).toHaveValue("其实我没用过。");
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-opener.png")});
  await page.getByRole("button", {name:"取消引用"}).click();
  await expect(chip).toHaveCount(0);
  await expect(input).toHaveValue("其实我没用过。");
  await recall.click();
  fixture.reply = "最后一瓶药水也没舍得用？";
  const recalled = await send();
  expect(recalled.user_input).toContain("其实我没用过。");
  expect(recalled.user_input).toContain("> " + line);
  expect(JSON.stringify(recalled.chat_history)).not.toContain(line);
  await expect(chip).toHaveCount(0);
  await page.reload();
  await expect(page.getByText(fixture.reply, {exact:true})).toBeVisible();
  await expect(recall).toHaveCount(0);
  await expect(page.getByText(line, {exact:true})).toBeHidden();
  await page.getByText("引用 · 大肥鱼的开场").click();
  await expect(page.getByText(line, {exact:true})).toBeVisible();
  await expect(page.getByRole("article", {name:"你的消息"}).getByText("哈哈哈我就是", {exact:true})).toBeVisible();
});

test("a missing duration is offered locally and sent only after an explicit click", async ({page}, info) => {
  const fixture = {reply:"那十分钟现在还在替你还债呢。"};
  await installApiFixture(page, fixture);
  await page.goto("/");
  await page.getByRole("button", {name:"对话设置", exact:true}).click();
  await page.getByRole("button", {name:"大肥鱼", exact:true}).click();
  const hello = page.getByRole("region", {name:"大肥鱼的开场"});
  for (let i = 0; i < 2; i++) await hello.getByRole("button", {name:"换个话题"}).click();
  const line = await hello.locator("h2").innerText();
  const input = page.getByLabel("输入学习问题");
  const sent: string[] = [];
  page.on("request", r => {
    if (r.method() === "POST" && new URL(r.url()).pathname === "/chat/stream") sent.push(r.postDataJSON().user_input);
  });
  await input.fill("哈哈哈我就是");
  await input.press("Enter");
  await expect(page.getByText(fixture.reply, {exact:true})).toBeVisible();
  const offer = page.getByRole("button", {name:"带上前提 · 脚本每天省两秒"});
  await input.fill("其实我花了两个小时。");
  await expect(offer).toBeInViewport();
  await input.fill("换个话题，说说 Java");
  await expect(offer).toHaveCount(0);
  await input.fill("其实我花了两个小时。");
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-premise.png")});
  await offer.click();
  await expect(page.locator(".message-reply")).toContainText(line);
  expect(sent).toEqual(["哈哈哈我就是"]);
  await input.press("Enter");
  await expect.poll(() => sent.length).toBe(2);
  expect(sent[1]).toContain("其实我花了两个小时。");
  expect(sent[1]).toContain("> " + line);
});

test("question-only mode keeps the fish starter out of the request", async ({page}) => {
  await installApiFixture(page, {cloudContextPolicy:"question_only"});
  await page.goto("/");
  await page.getByRole("button", {name:"对话设置", exact:true}).click();
  await page.getByRole("button", {name:"大肥鱼", exact:true}).click();
  await expect(page.getByRole("region", {name:"大肥鱼的开场"})).toContainText("速通玩家");
  const input = page.getByLabel("输入学习问题");
  await input.fill("哈哈，确实。");
  await expect(page.getByText(/回复大肥鱼/)).toHaveCount(0);
  const request = page.waitForRequest(r => r.method() === "POST" && new URL(r.url()).pathname === "/chat/stream");
  await input.press("Enter");
  const body = (await request).postDataJSON();
  expect(body.chat_history).toEqual([]);
  expect(body.user_input).toBe("哈哈，确实。");
  expect(JSON.stringify(body)).not.toContain("速通玩家");
  await expect(page.getByText(FIRST_REPLY, {exact:true})).toBeVisible();
});

test("fish starts locally, switches topic and only drafts when asked", async ({page}, info) => {
  await installApiFixture(page);
  const sent: string[] = [];
  page.on("request", r => {
    if (r.method() === "POST" && /\/chat(?:\/stream)?$/.test(new URL(r.url()).pathname)) sent.push(r.url());
  });
  await page.goto("/");
  await page.getByRole("button", {name:"对话设置", exact:true}).click();
  await page.getByRole("button", {name:"大肥鱼", exact:true}).click();
  const hello = page.getByRole("region", {name:"大肥鱼的开场"});
  await expect(hello).toContainText("速通玩家");
  await expect.poll(() => hello.locator("img").evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  if (process.env.UI_EVIDENCE_DIR) {
    await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-fish.png")});
  }
  for (const width of info.project.name === "desktop-chromium" ? [320, 768, 1024, 1440] : []) {
    await page.setViewportSize({width, height: 800});
    await expect(hello.getByRole("button",{name:"聊聊这个"})).toBeInViewport();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
  if (info.project.name === "desktop-chromium") {
    await page.setViewportSize({width:320, height:568});
    await hello.getByRole("button",{name:"查看大肥鱼立绘"}).click();
    const small = page.getByRole("dialog",{name:"大肥鱼立绘"});
    await small.getByRole("button",{name:"发现新鲜事"}).click();
    expect(await small.evaluate(el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight)).toBe(true);
    await page.keyboard.press("Escape");
    await expect(small).not.toBeVisible();
    await page.setViewportSize({width:1440, height:800});
  }
  await hello.getByRole("button",{name:"查看大肥鱼立绘"}).click();
  const dialog = page.getByRole("dialog",{name:"大肥鱼立绘"});
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button",{name:"立绘", exact:true})).toHaveAttribute("aria-pressed","true");
  await expect.poll(() => dialog.locator(".fish-stage img").evaluate((img: HTMLImageElement) => img.naturalHeight)).toBeGreaterThan(0);
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-portrait.png")});
  for (const label of ["得意", "心虚", "认真研究", "发现新鲜事"]) {
    const choice = dialog.getByRole("button", {name: label});
    await expect(choice).toBeInViewport();
    await choice.click();
    await expect(choice).toHaveAttribute("aria-pressed", "true");
    await expect(dialog.locator("strong")).toHaveText(label);
    await expect(dialog.locator(".fish-stage .fish-face")).toBeVisible();
  }
  await expect(dialog).toContainText("镜子里的猫");
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-discovery.png")});
  await dialog.getByRole("button", {name:"立绘", exact:true}).click();
  await expect(dialog.locator(".fish-stage img")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await hello.getByRole("button", {name:"换个话题"}).click();
  await expect(hello).toContainText("恐怖片");
  const input = page.getByLabel("输入学习问题");
  await input.fill("保留我写的。");
  await hello.getByRole("button", {name:"聊聊这个"}).click();
  await expect(input).toHaveValue(/保留我写的。\s+恐怖片/);
  await expect(input).toBeFocused();
  expect(sent).toEqual([]);
});

test("fish checks titles on demand, reads just the chosen note and leaves a skipped topic out of chat", async ({page}, info) => {
  await installApiFixture(page);
  const saved = (name: string, id: string, status = "active") => ({
    title: "讨论摘记 · " + name + " · 0123456789abcdef", source_path: id + ".md", document_id: id,
    revision_id: "rev-" + id, content_hash: id, file_type: "md", metadata: {}, chunks: 1, evidence_status: status,
  });
  const film = saved("恐怖片的留白", "film");
  const documents = [saved("速通的快乐", "speed"), saved("恐怖片旧稿", "old", "excluded"), film];
  let catalog = 0;
  const reads: string[] = [];
  const sent: string[] = [];
  page.on("request", r => {
    if (r.method() === "POST" && /\/chat(?:\/stream)?$/.test(new URL(r.url()).pathname)) sent.push(r.postData() ?? "");
  });
  await page.route("**/knowledge-base/documents", async route => {
    catalog++;
    await route.fulfill({json:{documents, index_version:1, index_exists:true, chunks:3}});
  });
  await page.route("**/knowledge-base/documents/*/reading?*", async route => {
    const url = new URL(route.request().url());
    reads.push(url.pathname + "@" + url.searchParams.get("expected_revision"));
    await route.fulfill({json:{...film, scope:"knowledge", representation:"indexed_text", schema_version:"document-reading-v1",
      parser_version:"fixture", start_line:1, end_line:6, total_lines:6,
      text:"## 我的提问\n> 长镜头里怎么让人忘记时间？\n## 我的批注\n> 恐怖片里音乐突然停了，我就不敢睁眼了。\n## 助手回答（待核实）\n> 可以把镜头停在门把手上。"}});
  });
  await page.goto("/");
  await page.getByRole("button", {name:"对话设置", exact:true}).click();
  await page.getByRole("button", {name:"大肥鱼", exact:true}).click();
  const hello = page.getByRole("region", {name:"大肥鱼的开场"});
  await hello.getByRole("button", {name:"换个话题"}).click();
  expect(catalog).toBe(0);
  await hello.getByRole("button", {name:"从摘记找话题"}).click();
  await expect(hello.locator(".fish-choice")).toHaveText(["恐怖片的留白", "速通的快乐"]);
  expect(catalog).toBe(1);
  expect(reads).toEqual([]);
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-choices.png")});
  await hello.getByRole("button", {name:"恐怖片的留白"}).click();
  await expect(hello.locator("h2")).toContainText("门轴");
  await expect(hello).not.toContainText("门把手");
  expect(reads).toEqual(["/knowledge-base/documents/film/reading@rev-film"]);
  const input = page.getByLabel("输入学习问题");
  await expect(input).toHaveValue("");
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-revisit.png")});
  await hello.getByRole("button", {name:"换一句"}).click();
  await expect(hello.locator("h2")).toContainText("长镜头");
  await hello.getByRole("button", {name:"接着聊"}).click();
  await expect(input).toHaveValue(/长镜头[\s\S]+直接说说你的看法/);
  await expect(input).not.toHaveValue(/门轴|门把手|睁眼/);
  await input.fill("哈哈，确实。");
  await hello.getByRole("button", {name:"先放一放"}).click();
  await expect(input).toHaveValue("哈哈，确实。");
  await expect(page.getByText(/回复大肥鱼/)).toHaveCount(0);
  expect(sent).toEqual([]);
  await input.press("Enter");
  await expect(page.getByText(FIRST_REPLY, {exact:true})).toBeVisible();
  expect(sent).toHaveLength(1);
  expect(sent[0]).not.toMatch(/恐怖片|不敢睁眼|门把手|门轴|长镜头/);
});
