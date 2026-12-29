import { expect, test } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";

test("workspace shortcuts keep the draft and expose settings and budget", async ({page}, info) => {
  const session = makeLearningSession();
  const fixture = await installApiFixture(page, {session, runtimeProfile: {
    budget: {scope:"process", cap_micros:2000000, reserved_micros:122921, remaining_micros:1877079, calls:13},
    process_usage: {calls:13, usage_calls:13, priced_calls:13, estimated_cost_cny:0.06145672,
      prompt_tokens:204314, completion_tokens:2294, cached_tokens:155136},
  }});
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.goto("/");
  const input = page.getByLabel("输入学习问题");
  await expect(page.getByText("我们已经确认每轮会缩小搜索区间。", {exact:true})).toBeVisible();
  await input.fill("下一步怎么做？");
  const mobile = page.viewportSize()!.width <= 900;
  const history = page.getByLabel("打开会话历史");
  if (mobile) await history.click();
  const tools = page.locator(".workspace-navigation-actions:visible");
  const profile = tools.locator(".workspace-menu-trigger");
  await expect(profile).toBeInViewport();
  await page.evaluate(() => document.fonts.ready);
  const settings = tools.getByRole("button", {name:"打开设置"});
  const upload = tools.getByRole("button", {name:"上传学习资料"});
  const close = tools.getByRole("button", {name:"整理学习"});
  await expect(settings).toBeInViewport({ratio:1});
  await expect(settings).toHaveCSS("width", "44px");
  expect((await close.boundingBox())!.y).toBe((await upload.boundingBox())!.y);
  await tools.screenshot({path:info.outputPath("footer.png"), animations:"disabled"});
  await page.screenshot({path:info.outputPath("workspace.png"), animations:"disabled"});
  await profile.click();
  const panel = tools.locator(".workspace-menu-popover");
  await expect(panel.getByText("¥0.061")).toBeVisible();
  await panel.screenshot({path:info.outputPath("menu.png"), animations:"disabled"});
  await page.screenshot({path:info.outputPath("open.png"), animations:"disabled"});
  await expect(panel).toBeInViewport({ratio:1});
  await panel.getByText("服务限额").click();
  await expect(panel.getByText("预算剩余 ¥1.88")).toBeInViewport({ratio:1});
  await profile.press("Escape");
  await expect(profile).toBeFocused();
  await settings.press("Enter");
  const dialog = page.getByRole("dialog", {name:"设置", exact:true});
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("radio", {name:"蓝白"})).toBeChecked();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(mobile ? history : settings).toBeFocused();
  await expect(input).toHaveValue("下一步怎么做？");
  if (mobile) await history.click();
  const chooser = page.waitForEvent("filechooser");
  await upload.click();
  expect((await chooser).isMultiple()).toBe(true);
  await expect(input).toHaveValue("下一步怎么做？");
  expect(fixture.unexpectedApiPaths).toEqual([]);
});

test("resized and folded sidebars keep each workspace action reachable", async ({page}, info) => {
  test.skip(page.viewportSize()!.width <= 1100, "Desktop sidebar only");
  const session = makeLearningSession();
  await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.goto("/");
  const footer = page.locator(".session-sidebar .workspace-navigation-actions");
  await expect(footer.getByRole("button", {name:"整理学习"})).toBeVisible();
  await page.getByLabel("调整左侧导航宽度").press("Home");
  await expect(page.locator(".session-sidebar")).toHaveCSS("width", "180px");
  await footer.screenshot({path:info.outputPath("minimum.png"), animations:"disabled"});
  expect(await footer.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.getByRole("button", {name:"收起侧栏"}).click();
  await expect(footer.getByRole("button", {name:"打开设置"})).toBeHidden();
  for (const name of ["整理学习","上传学习资料"]) {
    await expect(footer.getByRole("button", {name}).locator("svg")).toBeInViewport({ratio:1});
  }
  await footer.screenshot({path:info.outputPath("folded.png"), animations:"disabled"});
  await footer.getByLabel("打开更多学习工具").click();
  await footer.getByRole("menuitem", {name:/设置/}).click();
  await expect(page.getByRole("dialog", {name:"设置", exact:true})).toBeVisible();
});
