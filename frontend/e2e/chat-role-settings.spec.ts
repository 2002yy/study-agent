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
    const request = page.waitForRequest(request => request.method() === "POST" && /\/chat(?:\/stream)?$/.test(new URL(request.url()).pathname));
    await input.press("Enter");
    expect((await request).postDataJSON()).toMatchObject({ selected_role: role, user_input: "保留的学习问题" });
    await expect(page.getByText(FIRST_REPLY, { exact: true })).toBeVisible();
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
