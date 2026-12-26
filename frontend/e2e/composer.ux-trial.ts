// Offline user study. Only a human-reviewed list of UI actions is replayed.
import { test, expect } from "@playwright/test";
import { writeFile } from "node:fs/promises";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";

test("observe the composer after each chosen action", async ({page, isMobile}, info) => {
  const session = makeLearningSession();
  await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  const blocked: string[] = [];
  await page.route(/\/(?:chat|chat\/stream|draft-completions)(?:\?|$)/, route => {
    blocked.push("unexpected request");
    return route.abort();
  });
  await page.goto("/");
  await expect(page.getByText("我们已经确认每轮会缩小搜索区间。", {exact:true})).toBeVisible();
  const field = page.getByLabel("输入学习问题");
  const composer = page.locator(".composer-main");
  const accept = composer.getByRole("button", {name:/^接受补全/});
  const actions = {
    focus: () => field.focus(),
    preview: async () => {
      const box = await composer.locator('div[aria-hidden="true"] > span').boundingBox();
      if (!box) throw Error("Preview is not visible");
      const x = box.x + box.width / 2;
      const y = box.y + box.height / 2;
      if (isMobile) await page.touchscreen.tap(x, y);
      else await page.mouse.click(x, y);
    },
    tab: () => field.press("Tab"),
    escape: () => field.press("Escape"),
    accept: () => isMobile ? accept.tap() : accept.click(),
    settings: () => composer.getByRole("button", {name:"对话设置", exact:true}).click(),
    prediction: () => composer.getByRole("button", {name:"预测设置", exact:true}).click(),
    toggle: () => composer.getByRole("checkbox", {name:"预测下一句与输入补全"}).click(),
    clear: () => field.fill(""),
    type: () => field.fill("能不能举"),
    reload: async () => {
      await page.reload();
      await expect(page.getByText("我们已经确认每轮会缩小搜索区间。", {exact:true})).toBeVisible();
    },
  };
  const steps = ((isMobile ? process.env.UX_TOUCH_STEPS : undefined) || process.env.UX_STEPS || "").split(",").filter(Boolean);
  if (steps.length > 12 || steps.some(s => !Object.prototype.hasOwnProperty.call(actions, s))) throw Error("Invalid UX steps");
  const observations = [];
  for (const action of ["start", ...steps]) {
    if (action !== "start") await actions[action as keyof typeof actions]();
    await page.evaluate(() => new Promise<void>(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))));
    const state = await composer.evaluate(root => ({
      draft: root.querySelector("textarea")?.value,
      hint: root.querySelector("textarea")?.placeholder,
      preview: root.querySelector('div[aria-hidden="true"] > span')?.textContent ?? "",
      buttons: Array.from(root.querySelectorAll("button")).filter(b => b.getClientRects().length)
        .map(b => [b.innerText.trim(), b.getAttribute("aria-label"), b.disabled]),
      options: Array.from(root.querySelectorAll<HTMLInputElement>('input[type="checkbox"]'))
        .map(c => [c.parentElement?.innerText.trim(), c.checked]),
      overflow: document.documentElement.scrollWidth > innerWidth,
    }));
    observations.push({action, ...state, blocked:blocked.length});
    console.log(info.project.name, action, JSON.stringify(state));
    const path = info.outputPath(observations.length + "-" + action + ".png");
    await composer.screenshot({path});
    await info.attach(action, {path, contentType:"image/png"});
  }
  const path = info.outputPath("observations.json");
  await writeFile(path, JSON.stringify(observations, null, 2));
  await info.attach("observations", {path, contentType:"application/json"});
  expect(blocked).toEqual([]);
});
