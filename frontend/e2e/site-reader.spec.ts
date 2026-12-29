import { expect, test, type Page } from "@playwright/test";
import { installApiFixture } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

const options = [
  ["掘金","juejin","7338651990476161063","读取这篇文章","https://juejin.cn/post/"],
  ["GitHub","github","study/project","读取 README","https://github.com/"],
  ["小红书","xiaohongshu","0123456789abcdef01234567","读取这条笔记","https://www.xiaohongshu.com/explore/"],
  ["YouTube","youtube","abcdefghijk","","https://www.youtube.com/watch?v="],
];

async function setup(page: Page, webPolicy: "auto"|"ask"|"off") {
  const fixture=await installApiFixture(page,{webPolicy});
  const events: Record<string,unknown>[]=[];
  await page.route("**/runtime/site-*",async route=>{
    const body=route.request().postDataJSON();
    events.push(body);
    if (route.request().url().endsWith("/site-logins")) return route.fulfill({json:{outcome:"continued"}});
    const key=options.find(o=>o[1]===body.site)![2];
    if (body.key) return route.fulfill({json:{key,text:"测试正文。<script>外部文字</script>\n第二段"}});
    const item={title:"Vue 入门示例",text:"练习一个组件",author:"小林",key};
    return route.fulfill({json:{items:[item,{...item,key:"../admin"},{...item,key:key.slice(0,-1)+"8",title:"第二篇"}]}});
  });
  await page.route("https://www.youtube-nocookie.com/**",route=>route.fulfill({contentType:"text/html",body:"player"}));
  await page.goto("/");
  return {field:page.getByLabel("输入学习问题"),events,fixture};
}

for (const [label,site,key,action,source] of options) {
  test(label+" opens only on submit and keeps a local, attributable draft",async ({page},info)=>{
    const {field,events,fixture}=await setup(page,"auto");
    await field.fill("大肥鱼，打开"+label+"刷Vue");
    await expect(page.getByRole("button",{name:"打开 "+label})).toBeVisible();
    expect(events).toEqual([]);
    await field.press("Enter");
    const panel=page.locator(".site-feed-reader");
    await expect(panel.getByRole("link")).toHaveAttribute("href",source+key);
    await expect(panel.getByRole("group").getByRole("button")).toHaveCount(2);
    expect(events).toEqual([{topic:"Vue",site,confirmed:false,request_id:expect.any(String)}]);
    if(action){
      await panel.getByRole("button",{name:action}).click();
      await expect(panel.locator("article p")).toContainText("<script>");
      await expect(panel.locator("script")).toHaveCount(0);
      expect(events[1]).toEqual({site,key,confirmed:false,request_id:expect.any(String)});
    } else {
      await expect(panel.locator("iframe")).toHaveAttribute("src","https://www.youtube-nocookie.com/embed/abcdefghijk?autoplay=1");
      await expect(panel.locator("iframe")).toHaveAttribute("sandbox","allow-scripts allow-same-origin allow-presentation");
    }
    if(label==="掘金") await page.screenshot({path:info.outputPath("article.png")});
    await panel.getByRole("button",{name:"下一条",exact:true}).click();
    await expect(panel.locator("h3")).toHaveText("第二篇");
    if(!action) await expect(panel.locator("iframe")).toHaveAttribute("src",/abcdefghij8/);
    await panel.getByRole("button",{name:action?"引用摘要":"引用简介"}).click();
    expect(await field.inputValue()).toContain(source+key.slice(0,-1)+"8");
    if(!action) expect(await field.inputValue()).toContain("不含视频内容");
    expect(fixture.sessions).toHaveLength(0);
    expect(fixture.unexpectedApiPaths).toEqual([]);
    expect(await noHorizontalOverflow(page)).toBe(true);
  });
}

test("login wall: no automatic login, explicit retry, new consent for details",async ({page},info)=>{
  const {field,events}=await setup(page,"ask");
  await page.route("**/runtime/site-searches",route=>route.fulfill({status:403,json:{detail:"网站需要登录或验证"}}),{times:1});
  await field.fill("换成小红书，看看Vue");
  await field.press("Enter");
  await page.getByRole("button",{name:"允许本次搜索"}).click();
  await expect(page.getByText("网站需要登录或验证")).toBeVisible();
  expect(events).toHaveLength(0);
  await page.screenshot({path:info.outputPath("login-wall.png")});
  await page.getByRole("button",{name:"登录小红书"}).click();
  await expect(page.getByText(/已返回/)).toBeVisible();
  expect(events).toEqual([{site:"xiaohongshu",confirmed:true,request_id:expect.any(String)}]);
  await page.getByRole("button",{name:"重试"}).click();
  await page.getByRole("button",{name:"允许联网读取这条笔记"}).click();
  await expect(page.locator("article p")).toContainText("测试正文");
  expect(events.map(e=>e.confirmed)).toEqual([true,true,true]);
});

test("switching platform removes the old player and draft attribution is explicit",async ({page})=>{
  const {field,events}=await setup(page,"auto");
  await field.fill("打开油管播放Vue");
  await field.press("Enter");
  await expect(page.getByTitle("YouTube 视频播放器")).toBeVisible();
  const tabs=page.getByRole("navigation",{name:"阅读工作区"});
  if(await tabs.isVisible()) await tabs.getByText("对话").click();
  await field.fill("换成 GitHub");
  await field.press("Enter");
  await expect(page.getByRole("button",{name:"读取 README"})).toBeVisible();
  await expect(page.getByTitle("YouTube 视频播放器")).toHaveCount(0);
  expect(events.map(e=>e.site)).toEqual(["youtube","github"]);
  expect(events.map(e=>e.topic)).toEqual(["Vue","Vue"]);
});
