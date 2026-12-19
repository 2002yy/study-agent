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
  await hello.getByRole("button",{name:"查看大肥鱼立绘"}).click();
  const dialog = page.getByRole("dialog",{name:"大肥鱼立绘"});
  await expect(dialog).toBeVisible();
  await expect.poll(() => dialog.locator("img").evaluate((img: HTMLImageElement) => img.naturalHeight)).toBeGreaterThan(0);
  if (process.env.UI_EVIDENCE_DIR) await page.screenshot({path:join(process.env.UI_EVIDENCE_DIR, info.project.name+"-portrait.png")});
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
