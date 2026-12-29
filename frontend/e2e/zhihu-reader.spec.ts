import { expect, test, type Page } from "@playwright/test";
import { installApiFixture } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

const command = "大肥鱼，打开知乎刷一下程序员转行";
const first = {question_id:"123",answer_id:"1234567890123456789",title:"程序员想转行，可以从哪些方向开始？",
  votes:"126",author:"",text:"先列出最喜欢的工作内容，再寻找能复用已有经验的岗位。"};
const next = {...first,answer_id:"78",title:"从研发到产品经理，最难的是什么？",text:"先试试负责一个完整的小需求。"};
const article = {...first,author:"小林",text:"先试一次跨团队协作。\n\n用一个小项目验证自己的判断，再决定是否转行。"};

async function setup(page: Page, webPolicy: "auto"|"ask"|"off") {
  const fixture = await installApiFixture(page,{webPolicy});
  const calls: Record<string,unknown>[] = [];
  await page.route("**/runtime/zhihu-*",route=>{
    const body = route.request().postDataJSON();
    calls.push(body);
    return route.fulfill({json:body.topic ? {items:[first,next,{...next,answer_id:"../x"}]} : article});
  });
  const logins: Record<string,unknown>[] = [];
  await page.route("**/runtime/site-logins",route=>{
    logins.push(route.request().postDataJSON());
    return route.fulfill({json:{outcome:"continued"}});
  });
  await page.goto("/");
  const field = page.getByLabel("输入学习问题");
  return {field,calls,logins,fixture};
}

test("search, read, step, quote to a draft without sending",async ({page},info)=>{
  const {field,calls,fixture,logins}=await setup(page,"auto");
  await field.fill(command);
  await expect(page.getByRole("button",{name:"打开 知乎"})).toBeVisible();
  expect(calls).toEqual([]);
  await field.press("Enter");
  const group = page.getByRole("group",{name:"知乎回答列表"});
  await expect(group.getByRole("button")).toHaveCount(2);
  await expect(page.getByRole("link",{name:"查看原文"})).toHaveAttribute("href","https://www.zhihu.com/question/123/answer/"+first.answer_id);
  expect(calls).toEqual([{topic:"程序员转行",request_id:expect.any(String),confirmed:false}]);
  await page.getByRole("button",{name:"读取这条回答"}).click();
  await expect(page.getByText("可见正文")).toBeVisible();
  expect(calls[1]).toEqual({question_id:"123",answer_id:first.answer_id,confirmed:false,request_id:expect.any(String)});
  await page.screenshot({path:info.outputPath("reader.png")});
  const tabs = page.getByRole("navigation",{name:"阅读工作区"});
  if(await tabs.isVisible()) await tabs.getByText("对话").click();
  await field.fill("大肥鱼，下一条回答");
  await field.press("Enter");
  await expect(page.locator(".site-feed-reader h3")).toHaveText(next.title);
  await page.getByRole("button",{name:"上一条",exact:true}).click();
  await expect(page.getByText("小林")).toBeVisible();
  await page.locator(".site-feed-reader article p").evaluate(el=>{
    const range=document.createRange();
    range.setStart(el.firstChild!,0);
    range.setEnd(el.firstChild!,9);
    const sel=window.getSelection()!;
    sel.removeAllRanges();
    sel.addRange(range);
  });
  await page.getByRole("button",{name:"引用选段"}).click();
  await expect(field).toHaveValue(/> 先试一次跨团队协作/);
  expect(await field.inputValue()).not.toContain("小项目");
  expect(await field.inputValue()).toContain(first.answer_id);
  expect(calls).toHaveLength(2);
  expect(logins).toHaveLength(0);
  expect(fixture.sessions).toHaveLength(0);
  expect(fixture.unexpectedApiPaths).toEqual([]);
  expect(await noHorizontalOverflow(page)).toBe(true);
});

test("blocked results permit explicit login and manual retry, verify every read",async ({page})=>{
  const {field,calls,logins}=await setup(page,"ask");
  await page.route("**/runtime/zhihu-searches",r=>r.fulfill({status:403,json:{detail:"请在知乎登录"}}),{times:1});
  await field.fill(command);
  await field.press("Enter");
  await page.getByRole("button",{name:"允许本次搜索"}).click();
  await expect(page.getByText("请在知乎登录")).toBeVisible();
  expect(logins).toHaveLength(0);
  await page.getByRole("button",{name:"登录知乎"}).click();
  await expect(page.getByText(/已返回。登录状态/)).toBeVisible();
  expect(logins).toEqual([{site:"zhihu",confirmed:true,request_id:expect.any(String)}]);
  expect(calls).toHaveLength(0);
  await page.getByRole("button",{name:"重试"}).click();
  const read = page.getByRole("button",{name:"允许联网读取这条回答"});
  await expect(read).toBeVisible();
  expect(calls).toHaveLength(1);
  await page.route("**/runtime/zhihu-answer-reads",r=>r.fulfill({json:next}),{times:1});
  await read.click();
  await expect(page.getByText("回答不匹配，请查看原文。")).toBeVisible();
  await expect(page.locator(".site-feed-reader article p")).toHaveText(first.text);
  await read.click();
  await expect(page.getByText("可见正文")).toBeVisible();
  expect(calls.map(c=>c.confirmed)).toEqual([true,true]);
});

test("off preserves the command",async ({page})=>{
  const {field,calls,logins}=await setup(page,"off");
  await field.fill(command);
  await expect(page.getByRole("button",{name:"打开 知乎"})).toBeDisabled();
  await field.press("Enter");
  await expect(field).toHaveValue(command);
  expect([...calls,...logins]).toEqual([]);
});

test("late answer cannot replace another card or enter its draft",async ({page})=>{
  const {field}=await setup(page,"auto");
  let finish!: () => void;
  const wait = new Promise<void>(resolve=>{finish=resolve;});
  await page.route("**/runtime/zhihu-answer-reads",async route=>{
    await wait;
    await route.fulfill({json:article});
  });
  await field.fill(command);
  await field.press("Enter");
  await page.getByRole("button",{name:"读取这条回答"}).click();
  await expect(page.getByText("正在读取知乎回答…")).toBeVisible();
  await page.getByRole("button",{name:"下一条",exact:true}).click();
  finish();
  await expect(page.locator(".site-feed-reader article p")).toHaveText(next.text);
  await page.getByRole("button",{name:"引用摘要"}).click();
  await expect(field).toHaveValue(/先试试负责一个完整的小需求/);
  expect(await field.inputValue()).not.toContain(first.answer_id);
});

test("settings login is opt-in and offers all paired sites",async ({page},info)=>{
  const {logins}=await setup(page,"ask");
  const menu = page.getByLabel("打开更多学习工具").filter({visible:true});
  if (!await menu.isVisible()) await page.getByLabel("打开会话历史").click();
  await menu.click();
  await page.getByRole("menuitem",{name:/设置/}).click();
  await page.getByText("网站登录 · 配对浏览器").click();
  const card=page.locator(".site-login-setting");
  await expect(card.getByRole("button")).toHaveCount(6);
  expect(logins).toHaveLength(0);
  await card.getByRole("button",{name:"登录B 站"}).click();
  await expect(card.getByText(/已返回/)).toBeVisible();
  expect(logins[0].site).toEqual("bilibili");
  await card.scrollIntoViewIfNeeded();
  await page.screenshot({path:info.outputPath("login.png")});
  expect(await noHorizontalOverflow(page)).toBe(true);
});
