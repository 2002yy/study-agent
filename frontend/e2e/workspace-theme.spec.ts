import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

const themes = [["sky", "蓝白"], ["night", "深色"], ["jade", "翡翠"]] as const;

async function choose(page: Page, label: string) {
  const trigger = page.getByRole("button", { name: "更多对话操作" });
  await trigger.click();
  await expect(page.locator(".theme-picker")).toBeInViewport({ ratio: 1 });
  const radio = page.getByRole("radio", {name:label, exact:true});
  await expect(radio).toBeInViewport();
  await radio.check();
  await expect(radio).toBeChecked();
  await radio.press("Escape");
  await expect(trigger).toBeFocused();
  await page.locator(".topbar h1").click();
}

async function capture(page: Page, info: TestInfo, name: string) {
  await page.evaluate(() => document.fonts.ready);
  expect(await noHorizontalOverflow(page)).toBe(true);
  await page.screenshot({path:info.outputPath(name+".png"), animations:"disabled"});
}

test("theme preference keeps the new conversation usable and restores only valid choices", async ({page}, info) => {
  await installApiFixture(page);
  await page.goto("/");
  await expect(page.locator(".chat-welcome")).toBeVisible();
  const shell = page.locator(".app-shell");
  await expect(shell).toHaveAttribute("data-theme","sky");
  for (const [key, name] of themes) {
    await choose(page,name);
    await expect(shell).toHaveAttribute("data-theme",key);
    await expect(page.getByLabel("输入学习问题")).toBeInViewport();
    await capture(page,info,key+"-home");
  }
  await choose(page,"深色");
  await page.reload();
  await expect(shell).toHaveAttribute("data-theme","night");
  await page.evaluate(() => localStorage.setItem("study-agent:theme:v1","unknown"));
  await page.reload();
  await expect(shell).toHaveAttribute("data-theme","sky");
  await page.evaluate(() => {
    const save = Storage.prototype.setItem;
    Storage.prototype.setItem = function(key, value) {
      if (key === "study-agent:theme:v1") throw new DOMException("Blocked", "SecurityError");
      save.call(this, key, value);
    };
  });
  await choose(page,"深色");
  await expect(shell).toHaveAttribute("data-theme","night");
  await page.getByRole("button", { name: "更多对话操作" }).click();
  await expect(page.getByText("无法保存，仅本页生效")).toBeVisible();
  await capture(page,info,"night-menu");
});

test("changing colors keeps the same conversation, unsent text and side article", async ({page},info) => {
  const session = makeLearningSession();
  const question = "为什么二分查找找到目标后，还要继续向左找？";
  const answer = "如果只想找到**任意一个 5**，第一次命中就可以停。\n\n### 如果要找第一个呢？\n\n看这组有序数字：1、3、5、5、5、8、9。第一次查到的是中间的 5，它左边还有一个。\n\n先记下这个位置，再把右边界移到它左边。这样，即使之后找不到另一个 5，手里也有答案。";
  session.detail.messages[0].content = session.detail.turns[0].user_message = question;
  session.detail.messages[1].content = session.detail.turns[0].assistant_message = answer;
  await installApiFixture(page,{session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.goto("/");
  await expect(page.getByText(question, {exact:true})).toBeVisible();
  const field = page.getByLabel("输入学习问题");
  const draft = "能用 Python 写出来吗？";
  await field.fill(draft);
  for (const [key, name] of themes) {
    await choose(page,name);
    await expect(field).toHaveValue(draft);
    await capture(page,info,key+"-chat");
  }
  const launcher = page.getByRole("button", {name:"边看边聊",exact:true}).filter({visible:true});
  if (!await launcher.isVisible()) await page.getByLabel("打开会话历史").click();
  await launcher.click();
  const article = "二分查找的前提是序列有序。\n\n每次比较后，查找范围至少缩小一半。\n\n即使遇到了目标值，寻找左边界时也需要继续向左查找。";
  await page.getByLabel("粘贴文章").fill(article);
  await page.getByText("开始阅读", {exact:true}).click();
  const tabs = page.getByRole("navigation", {name:"阅读工作区"});
  const mobile = page.viewportSize()!.width <= 900;
  for (const [key, name] of themes) {
    if (mobile) await tabs.getByText("对话").click();
    await choose(page,name);
    await expect(field).toHaveValue(draft);
    if (mobile) await tabs.getByText("资料").click();
    await expect(page.locator(".side-article")).toContainText("每次比较后");
    await capture(page,info,key+"-article");
  }
});

test("settings and quick actions share a live system choice, including other tabs", async ({page, context}, info) => {
  await installApiFixture(page);
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  const shell = page.locator(".app-shell");
  await expect(shell).toHaveAttribute("data-theme", "sky");
  const menu = page.getByLabel("打开更多学习工具").filter({visible:true});
  if (!await menu.isVisible()) await page.getByLabel("打开会话历史").click();
  await menu.click();
  await capture(page, info, "sky-tools");
  await page.getByRole("menuitem", { name: /设置/ }).click();
  const settings = page.getByRole("region", { name: "学习设置" });
  await expect(settings.getByRole("radio", {name:"蓝白"})).toBeChecked();
  await capture(page, info, "sky-settings");
  await settings.getByRole("radio", { name:"跟随系统" }).check();
  await expect(shell).toHaveAttribute("data-theme", "night");
  const swatch = settings.getByRole("radio", {name:"跟随系统"});
  await expect(swatch).toHaveCSS("height", "14px");
  await capture(page, info, "night-settings");
  await expect(settings.getByText("学习方式", {exact:true})).toHaveCSS("color", "rgb(232, 237, 247)");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(shell).toHaveAttribute("data-theme", "sky");
  const other = await context.newPage();
  await installApiFixture(other);
  await other.goto("/");
  await choose(other, "深色");
  await expect(settings.getByRole("radio", { name:"深色" })).toBeChecked();
  await expect(shell).toHaveAttribute("data-theme", "night");
  await other.close();
  await page.getByRole("button", {name:"关闭设置", exact:true}).click();
  if (!await menu.isVisible()) await page.getByLabel("打开会话历史").click();
  await menu.click();
  await expect(page.locator(".workspace-usage").filter({visible:true})).toHaveCSS("background-color", "rgb(36, 46, 66)");
  await expect(menu).toHaveCSS("background-color", "rgb(41, 52, 75)");
  await capture(page, info, "night-tools");
  await page.getByRole("menuitem", {name:/资料与来源/}).click();
  await expect(page.locator(".sources-panel")).toBeVisible();
  await expect(page.locator(".sources-tab-panel .empty-state")).toHaveCSS("background-color", "rgb(29, 35, 49)");
  await capture(page, info, "night-sources");
  await page.getByRole("tab", {name:"我的资料"}).click();
  await capture(page, info, "night-library");
});
