import { expect, test, type Page } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";

async function historyPanel(page: Page) {
  await expect(page.getByLabel("输入学习问题")).toBeVisible();
  const history = page.getByRole("button", { name: "打开会话历史" });
  if ((page.viewportSize()?.width ?? 0) < 800 && await history.isVisible()) await history.click();
}

test("rename locks during save, preserves failed edits and reloads the retry", async ({page}) => {
  const session = makeLearningSession();
  const state = await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  const titles: string[] = [];
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/sessions/*/title", async route => {
    expect(route.request().method()).toBe("PATCH");
    const {title} = route.request().postDataJSON();
    titles.push(title);
    if (titles.length === 1) {
      await pending;
      return route.fulfill({status:503, json:{detail:"模拟临时失败"}});
    }
    Object.assign(state.sessions[0], {title, manual_title:title, title_source:"manual"});
    return route.fulfill({json:{session:state.sessions[0]}});
  });
  await page.goto("/");
  await historyPanel(page);
  await page.locator(".session-sidebar-row:visible").first().hover();
  await page.getByRole("button", {name:"重命名会话"}).last().click();
  const input = page.getByRole("textbox", {name:"会话标题", exact:true});
  const save = page.getByRole("button", {name:"保存标题"});
  await input.fill("边界复习");
  await input.press("Enter");
  try {
    await expect.poll(() => titles.length).toBe(1);
    await expect(save).toBeDisabled();
    await expect(input).not.toBeEditable({timeout:1500});
    await page.keyboard.press("Escape");
    await expect(input).toBeVisible();
  } finally { release(); }
  await expect(page.getByRole("alert").filter({hasText:"保存失败"})).toBeVisible();
  await expect(input).toHaveValue("边界复习");
  await save.click();
  await expect(input).toHaveCount(0);
  await expect(page.locator(".session-sidebar-row-main:visible")).toContainText("边界复习");
  await page.reload();
  await historyPanel(page);
  await expect(page.locator(".session-sidebar-row-main:visible")).toContainText("边界复习");
  expect(titles).toEqual(["边界复习", "边界复习"]);
});

async function openGroup(page: Page) {
  await historyPanel(page);
  await page.locator("summary.workspace-menu-trigger:visible").click();
  await page.getByRole("menuitem", {name:/实验室/}).click();
  await page.getByRole("button", {name:/群聊讨论/}).click();
}

test("mark read blocks duplicates, retries after failure and survives reload", async ({page}) => {
  await installApiFixture(page);
  const group = {group_thread_id:"", state:{}, content:"", unread:"测试", has_unread:true,
    started:true, message_count:2, unread_count:2, summary:""};
  let writes = 0;
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/wechat", route => route.fulfill({json:group}));
  await page.route("**/wechat/mark-read", async route => {
    expect(route.request().method()).toBe("POST");
    if (++writes === 1) {
      await pending;
      return route.fulfill({status:503, json:{detail:"模拟临时失败"}});
    }
    Object.assign(group, {unread:"", has_unread:false, unread_count:0});
    return route.fulfill({json:group});
  });
  await page.goto("/");
  await openGroup(page);
  const mark = page.getByRole("button", {name:"标记已读"});
  const panel = page.locator("#wechat");
  await expect(panel).toContainText("未读 2");
  try {
    await mark.dblclick();
    await expect.poll(() => writes).toBe(1);
    await expect(mark).toBeDisabled({timeout:1500});
  } finally { release(); }
  await expect(panel).toContainText("标记已读失败");
  await expect(panel).toContainText("未读 2");
  await mark.click();
  await expect(panel).toContainText("未读 0");
  await expect(panel).not.toContainText("标记已读失败");
  await page.reload();
  await openGroup(page);
  await expect(panel).toContainText("未读 0");
  expect(writes).toBe(2);
});
