import { expect, test, type Page } from "@playwright/test";
import { installApiFixture } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

const command = "大肥鱼，你打开b站刷二分查找";
async function setup(page: Page, webPolicy: "off"|"ask"|"auto") {
  const fixture = await installApiFixture(page, {webPolicy});
  await page.route("**/roles/dafeiyu", route => route.fulfill({
    json:{id:"dafeiyu", label:"大肥鱼", prompt:"", summary:"", description:""},
  }));
  const queries: Array<{topic:string; page:number; confirmed:boolean}> = [];
  const players: string[] = [];
  await page.route("**/runtime/bilibili-searches", async route => {
    const payload = route.request().postDataJSON();
    queries.push(payload);
    const items = payload.page === 1
      ? [{bvid:"BV1234567890",title:"二分查找入门"},{bvid:"BV1234567891",title:"查找左边界"},
        {bvid:"../evil",title:"不合法的视频"}]
      : [{bvid:"BV1234567891",title:"重复"},{bvid:"BV1234567892",title:"查找右边界"}];
    await route.fulfill({json:{items}});
  });
  await page.route("https://player.bilibili.com/**", async route => {
    players.push(route.request().url());
    await route.fulfill({contentType:"text/html",body:"<p>offline player fixture</p>"});
  });
  await page.goto("/");
  const field = page.getByLabel("输入学习问题");
  await field.fill(command);
  await expect(page.locator(".bili-command")).toBeVisible();
  expect(queries).toEqual([]);
  return {field, queries, players, fixture};
}

test("explicit topic opens the official player with native sound controls and a local list without chat", async ({page},info) => {
  const {field,queries,players,fixture} = await setup(page,"auto");
  await page.locator(".chat-role-settings-toggle").click();
  await page.getByRole("button", {name:"大肥鱼",exact:true}).click();
  await field.press("Enter");
  const player = page.getByTitle("B 站视频播放器");
  await expect(player).toHaveAttribute("src",/^https:\/\/player\.bilibili\.com\/player\.html\?bvid=BV1234567890&autoplay=1&danmaku=0&muted=0$/);
  await expect(player).toBeInViewport();
  const narrow = (await player.boundingBox())!.width < 420;
  await expect(page.getByRole("button",{name:"静音重播"})).toBeVisible({visible:narrow});
  await expect(page.getByText("点播放器内的扬声器开关声音。")).toBeVisible({visible:!narrow});
  await expect(page.getByText("不合法的视频")).toHaveCount(0);
  await expect(page.getByRole("group",{name:"B 站播放列表"}).getByRole("button")).toHaveCount(2);
  expect(queries).toEqual([{topic:"二分查找",page:1,confirmed:false,request_id:expect.any(String)}]);
  await page.screenshot({path:info.outputPath("feed.png"),animations:"disabled"});
  const tabs = page.getByRole("navigation",{name:"阅读工作区"});
  if (await tabs.isVisible()) await tabs.getByText("对话").click();
  await field.fill("大肥鱼，下一条");
  await field.press("Enter");
  await expect(player).toHaveAttribute("src", /BV1234567891/);
  await page.getByRole("button",{name:"上一条",exact:true}).click();
  await expect(player).toHaveAttribute("src", /BV1234567890/);
  await page.getByRole("button",{name:"下一条",exact:true}).click();
  await page.getByRole("button",{name:"换一批",exact:true}).click();
  await expect(player).toHaveAttribute("src", /BV1234567892/);
  expect(queries.map(row=>row.page)).toEqual([1,2]);
  await expect(page.getByText("重复",{exact:true})).toHaveCount(0);
  await expect.poll(()=>players.length).toBeGreaterThan(0);
  expect(await noHorizontalOverflow(page)).toBe(true);
  await page.getByRole("button",{name:"关闭边看边聊"}).click();
  await expect(player).toHaveCount(0);
  await expect(field).toHaveValue("");
  expect(fixture.sessions).toHaveLength(0);
  expect(fixture.unexpectedApiPaths).toEqual([]);
});

test("compact speaker restarts only the player and retains the choice across videos", async ({page}) => {
  await page.setViewportSize({width:360,height:780});
  const {field,queries,fixture} = await setup(page,"auto");
  await field.press("Enter");
  const player = page.getByTitle("B 站视频播放器");
  await page.getByRole("button",{name:"静音重播"}).click();
  await expect(player).toHaveAttribute("src", /BV1234567890&.*muted=1$/);
  await page.getByRole("button",{name:"下一条",exact:true}).click();
  await expect(player).toHaveAttribute("src", /BV1234567891&.*muted=1$/);
  await page.getByRole("button",{name:"开声重播"}).click();
  await expect(player).toHaveAttribute("src", /BV1234567891&.*muted=0$/);
  expect(queries).toHaveLength(1);
  expect(fixture.sessions).toHaveLength(0);
  expect(await noHorizontalOverflow(page)).toBe(true);
});

test("ask pauses before both external connections and reports a browser challenge", async ({page}) => {
  const {field,queries,players} = await setup(page,"ask");
  await field.press("Enter");
  const confirm = page.getByRole("button",{name:"允许本次搜索并播放"});
  await expect(confirm).toBeVisible();
  expect(queries).toEqual([]);
  expect(players).toEqual([]);
  await page.route("**/runtime/bilibili-searches", route=>route.fulfill({status:403,json:{detail:"请先完成验证"}}),{times:1});
  await confirm.click();
  await expect(page.getByText("请先完成验证")).toBeVisible();
  expect(players).toEqual([]);
  await page.getByRole("button",{name:"重试",exact:true}).click();
  await expect(page.getByTitle("B 站视频播放器")).toBeVisible();
  expect(queries[0].confirmed).toBe(true);
});

test("off keeps the command editable and makes no request",async ({page})=>{
  const {field,queries,players} = await setup(page,"off");
  await expect(page.getByRole("button",{name:"打开 B 站"})).toBeDisabled();
  await field.press("Enter");
  await expect(field).toHaveValue(command);
  await expect(page.locator(".side-reader")).toHaveCount(0);
  expect(queries).toEqual([]);
  expect(players).toEqual([]);
});
