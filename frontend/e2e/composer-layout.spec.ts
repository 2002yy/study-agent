import { expect, test } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

test("compact composer grows with text and sources launcher preserves the draft and focus", async ({ page }) => {
  const session = makeLearningSession();
  await installApiFixture(page, { session });
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.goto("/");
  await expect(page.getByText("我们已经确认每轮会缩小搜索区间。", { exact: true })).toBeVisible();
  const input = page.getByLabel("输入学习问题");
  const height = async () => (await input.boundingBox())!.height;
  await expect.poll(height).toBe(42);
  await input.fill("第一行\n第二行\n第三行\n第四行");
  await expect.poll(height).toBeGreaterThan(42);
  await input.fill(Array.from({ length: 20 }, (_, i) => `第 ${i + 1} 行问题`).join("\n"));
  await expect.poll(height).toBe(160);
  await expect(input).toHaveCSS("overflow-y", "auto");
  await input.fill("");
  await expect.poll(height).toBe(42);
  await input.fill("打开资料面板时保留的问题");
  const launcher = page.getByRole("button", { name: "打开资料与来源", exact: true });
  await launcher.click();
  const dialog = page.getByRole("dialog", { name: "资料与来源", exact: true });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("tab", { name: "本次回答依据" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("button", { name: "收起资料与来源", exact: true })).toHaveAttribute("aria-expanded", "true");
  await dialog.getByRole("button", { name: "关闭资料与来源", exact: true }).click();
  await expect(launcher).toBeFocused();
  await expect(input).toHaveValue("打开资料面板时保留的问题");
  if (page.viewportSize()!.width <= 900) await page.getByLabel("打开会话历史").click();
  const tools = page.locator(".workspace-navigation-actions").filter({ visible: true });
  const controls = tools.locator(".end-session-button, .sidebar-upload-button, .workspace-menu-trigger");
  await expect(controls).toHaveCount(3);
  for (const control of await controls.all()) {
    const profile = await control.locator(".workspace-service").isVisible();
    expect((await control.boundingBox())!.height).toBe(profile ? 52 : 44);
    await expect(control).toHaveCSS("font-size", "14px");
    await expect(control.locator(":scope > svg")).toHaveCSS("width", profile ? "32px" : "16px");
  }
  await page.keyboard.press("Escape");
  if (page.viewportSize()!.width <= 900) await page.setViewportSize({ width: 320, height: 568 });
  expect(await noHorizontalOverflow(page)).toBe(true);
  const title = (await page.locator(".topbar h1").boundingBox())!;
  expect(title.height).toBeLessThan(40);
  expect(title.width).toBeGreaterThan(100);
  const send = page.locator(".composer-footer button");
  const composer = (await page.locator(".composer-main").boundingBox())!;
  const sendBox = (await send.boundingBox())!;
  expect(sendBox.x + sendBox.width).toBeLessThanOrEqual(composer.x + composer.width);
  expect(sendBox.y + sendBox.height).toBeLessThanOrEqual(composer.y + composer.height);
});

test("dropping an unsupported file keeps the draft and reports the error inside the composer", async ({page}) => {
  const session = makeLearningSession();
  await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.goto("/");
  const input = page.getByLabel("输入学习问题");
  await input.fill("保留草稿");
  const files = await page.evaluateHandle(() => {
    const dt = new DataTransfer();
    dt.items.add(new File(["test"], "很长的文件名".repeat(18) + ".xyz"));
    return dt;
  });
  await input.dispatchEvent("dragover", {dataTransfer:files});
  await expect(page.getByText("松开以添加到本会话")).toBeVisible();
  await input.dispatchEvent("drop", {dataTransfer:files});
  await files.dispose();
  await expect(page.getByText("松开以添加到本会话")).toHaveCount(0);
  const error = page.locator(".composer-attachment-error");
  await expect(error).toContainText("本次文件未上传");
  await expect(input).toHaveValue("保留草稿");
  const outer = (await page.locator(".composer-main").boundingBox())!;
  const inner = (await error.boundingBox())!;
  expect(inner.x + inner.width).toBeLessThanOrEqual(outer.x + outer.width + 1);
  expect(await noHorizontalOverflow(page)).toBe(true);
});

test("glass controls keep predictions readable and respect reduced motion", async ({page}, info) => {
  const session = makeLearningSession();
  await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  // Exercise the original jade glass asset even though new installations default to blue.
  await page.addInitScript(() => localStorage.setItem("study-agent:theme:v1", "jade"));
  await page.goto("/");
  const input = page.getByLabel("输入学习问题");
  await input.focus();
  const ghost = page.locator(".draft-touch-preview");
  const send = page.locator(".composer-footer .send-button");
  const accept = page.getByRole("button", {name:/^接受补全/});
  await expect(accept).toBeVisible();
  if (page.viewportSize()!.width <= 320) {
    // Long predictions move below the field when they would clip the caret.
    await expect(accept).toContainText("能用一组数字演示每一步的区间变化吗？");
  } else {
    await expect(ghost).toBeVisible();
  }
  await expect(send).toBeDisabled();
  await page.screenshot({path: info.outputPath("prediction.png"), animations:"disabled"});
  await expect(ghost).toHaveCSS("color", "rgb(89, 101, 112)");
  await input.fill("为什么找到目标后还要继续向左查找？");
  await expect(send).toBeEnabled();
  await expect(send).toHaveCSS("background-image", /jade.glass/i);
  await expect(send).toHaveCSS("width", "44px");
  await expect(send).toHaveCSS("height", "44px");
  await page.screenshot({path: info.outputPath("compose.png"), animations:"disabled"});
  await send.focus();
  await expect.poll(() => send.evaluate(el => getComputedStyle(el, "::after").opacity)).toBe("1");
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.waitForFunction(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
  await expect(send).toHaveCSS("transition-duration", "0s");
  await expect.poll(() => send.evaluate(el => getComputedStyle(el, "::after").transitionDuration)).toBe("0s");
  await expect(input).toHaveValue("为什么找到目标后还要继续向左查找？");
  expect(await noHorizontalOverflow(page)).toBe(true);
});

test("glass controls use solid surfaces in high contrast and forced colors", async ({page}) => {
  // Start with the system preference already set, as on a high-contrast desktop.
  await page.emulateMedia({contrast:"more"});
  const session = makeLearningSession();
  await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.goto("/");
  const input = page.getByLabel("输入学习问题");
  await input.fill("为什么找到目标后还要继续向左查找？");
  const send = page.locator(".composer-footer .send-button");
  await expect(send).toBeEnabled();
  await expect(send).toHaveCSS("background-image", "none");
  await expect(page.locator(".composer-main")).toHaveCSS("backdrop-filter", "none");
  await expect(input).toHaveValue("为什么找到目标后还要继续向左查找？");
  await page.emulateMedia({contrast:"no-preference", forcedColors:"active"});
  await expect(send).toHaveCSS("background-image", "none");
  expect(await noHorizontalOverflow(page)).toBe(true);
});

test("late startup recovery preserves a draft entered in the visible composer", async ({page}) => {
  const session = makeLearningSession();
  await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/sessions/" + session.row.session_id, async route => {
    await pending;
    await route.fallback();
  });
  await page.goto("/");
  const input = page.getByLabel("输入学习问题");
  try {
    await input.fill("正在输入的草稿");
    await expect(input).toHaveValue("正在输入的草稿");
  } finally {
    release();
  }
  await expect(page.getByText("我们已经确认每轮会缩小搜索区间。", {exact:true})).toBeVisible();
  await expect(input).toHaveValue("正在输入的草稿");
  await expect(page.locator(".composer-footer .send-button")).toBeEnabled();
});
