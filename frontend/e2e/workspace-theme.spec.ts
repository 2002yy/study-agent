import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

const themes = [["sky", "蓝白"], ["night", "深色"], ["jade", "翡翠"]] as const;

async function choose(page: Page, label: string) {
  const trigger = page.getByRole("button", { name: "更多对话操作" });
  await trigger.click();
  await expect(page.locator(".theme-preview")).toBeInViewport({ ratio: 1 });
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

test("theme preview keeps the new conversation usable and restores only valid choices", async ({page}, info) => {
  await installApiFixture(page);
  await page.goto("/");
  await expect(page.locator(".chat-welcome")).toBeVisible();
  const shell = page.locator(".app-shell");
  await expect(shell).toHaveAttribute("data-theme","jade");
  for (const [key, name] of themes) {
    await choose(page,name);
    await expect(shell).toHaveAttribute("data-theme",key);
    await expect(page.getByLabel("输入学习问题")).toBeInViewport();
    await capture(page,info,key+"-home");
  }
  await choose(page,"深色");
  await page.reload();
  await expect(shell).toHaveAttribute("data-theme","night");
  await page.evaluate(() => sessionStorage.setItem("study-agent:workspace-preview:v1","unknown"));
  await page.reload();
  await expect(shell).toHaveAttribute("data-theme","jade");
  await page.evaluate(() => {
    const save = Storage.prototype.setItem;
    Storage.prototype.setItem = function(key, value) {
      if (key === "study-agent:workspace-preview:v1") throw new DOMException("Blocked", "SecurityError");
      save.call(this, key, value);
    };
  });
  await choose(page,"蓝白");
  await expect(shell).toHaveAttribute("data-theme","sky");
  await page.getByRole("button", { name: "更多对话操作" }).click();
  await capture(page,info,"sky-menu");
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
