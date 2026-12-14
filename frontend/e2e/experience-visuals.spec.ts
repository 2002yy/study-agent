import { expect, test } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "./api-fixture";
import { noHorizontalOverflow } from "./journey-metrics";

test("expressive portrait and readable chart share the conversation width", async ({ page }, info) => {
  if (info.project.name === "mobile-chromium") await page.setViewportSize({ width: 375, height: 812 });
  const session = makeLearningSession();
  const answer = [
    "把每天的阅读量放在一起，就能看清差别。",
    "```study-ui",
    JSON.stringify({ type: "chart", title: "示意：三天的阅读记录", unit: "页", points: [
      { label: "星期一", value: 12 }, { label: "星期二", value: 20 }, { label: "星期三", value: 16 },
    ] }),
    "```",
    "以上是演示数据，用来说明比较方法，不是你的真实学习记录。",
  ].join("\n\n");
  session.detail.messages[0].content = "阅读记录怎样展示更清楚？";
  session.detail.messages[1].content = answer;
  session.detail.turns[0].assistant_message = answer;
  await installApiFixture(page, { session });
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.goto("/");
  const portrait = page.locator(".message.assistant > .avatar img");
  await expect.poll(() => portrait.evaluate(img => (img as HTMLImageElement).naturalWidth)).toBe(512);
  const avatar = (await portrait.boundingBox())!;
  expect(avatar.width).toBe(page.viewportSize()!.width <= 600 ? 70 : 86); // 1px frame on each side
  const card = page.getByRole("region", { name: "示意：三天的阅读记录", exact: true });
  await expect(card.getByText("星期二", { exact: true }).first()).toBeVisible();
  await expect(card.getByText("单位：页")).toBeVisible();
  await expect(card.locator(".answer-bar-value").nth(1)).toHaveText("20");
  await expect(card.locator(".answer-bar-label").first()).toHaveCSS("font-size", "14px");
  await page.locator(".conversation").evaluate(el => {
    const message = el.querySelector(".message.assistant")!;
    el.scrollTop += message.getBoundingClientRect().top - el.getBoundingClientRect().top - 24;
  });
  if (process.env.UI_EVIDENCE_DIR) {
    mkdirSync(process.env.UI_EVIDENCE_DIR, { recursive: true });
    await page.screenshot({ path: join(process.env.UI_EVIDENCE_DIR, `${info.project.name}-portrait-chart.png`), animations: "disabled" });
  }
  await card.getByRole("button", { name: "图表类型" }).click();
  await card.getByRole("button", { name: "折线图" }).click();
  await expect(card.getByRole("img")).toHaveAccessibleName(/折线图/);
  await card.getByText("查看完整数据").click();
  await expect(card.getByRole("table")).toContainText("20");
  await expect(card.getByRole("columnheader", { name: "数值（页）" })).toBeVisible();
  if (page.viewportSize()!.width < 600) await page.setViewportSize({ width: 320, height: 568 });
  expect(await noHorizontalOverflow(page)).toBe(true);
});

test("compare the same point, expand, return and carry the difference into a draft", async ({page}) => {
  const session = makeLearningSession();
  const card = { type:"chart", view:"line", title:"比较月费", unit:"元",
    comparison:{current:"修正后",baseline:"原方案"},
    points:[{label:"0%",value:144,baseline:144},{label:"90%",value:122.4,baseline:111.6}] };
  const answer = ["```study-ui", JSON.stringify(card), "```"].join("\n");
  session.detail.messages[1].content = answer;
  session.detail.turns[0].assistant_message = answer;
  await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.goto("/");
  const slider = page.getByLabel("选择数据点");
  await expect(page.locator(".chart-plot text").last()).toHaveText("90%");
  expect(await page.locator(".answer-chart-scroll").evaluate(el=>el.scrollWidth <= el.clientWidth)).toBe(true);
  await slider.press("End");
  await expect(slider).toHaveAttribute("aria-valuetext", /122.4.*111.6.*\+10\.8/);
  await page.getByLabel("放大图表").click();
  await expect(page.getByRole("dialog",{name:"比较月费"})).toBeVisible();
  await slider.press("Home");
  await slider.press("Escape");
  await expect(page.getByRole("dialog",{name:"比较月费"})).toHaveCount(0);
  await expect(slider).toHaveValue("0");
  await page.locator(".chart-plot rect").last().click();
  await page.getByText("追问这个点").click();
  await expect(page.getByLabel("输入学习问题")).toHaveValue(/90%.*差额 \+10\.8 元/);
  expect(await noHorizontalOverflow(page)).toBe(true);
});

test("image detail and external audio require an explicit action", async ({page}) => {
  const session = makeLearningSession();
  const media = {type:"media",kind:"audio",title:"声音示例",src:"https://media.example.org/sample.wav",cues:[{seconds:1,label:"第 1 秒"}]};
  const answer = ["![界面细节](/assets/avatars/nahida.png)", "", "```study-ui",JSON.stringify(media),"```"].join("\n");
  session.detail.messages[1].content = answer;
  session.detail.turns[0].assistant_message = answer;
  await installApiFixture(page,{session});
  let requests = 0;
  await page.route(media.src, async route => {
    requests++;
    // Two seconds of silence at 8 kHz, mono PCM.
    const wav = Buffer.alloc(32044);
    wav.write("RIFF"); wav.writeUInt32LE(wav.length - 8,4); wav.write("WAVEfmt ",8);
    wav.writeUInt32LE(16,16); wav.writeUInt16LE(1,20); wav.writeUInt16LE(1,22);
    wav.writeUInt32LE(8000,24); wav.writeUInt32LE(16000,28); wav.writeUInt16LE(2,32);
    wav.writeUInt16LE(16,34); wav.write("data",36); wav.writeUInt32LE(32000,40);
    const range = route.request().headers().range?.match(/^bytes=(\d+)-(\d*)$/);
    const start = Number(range?.[1] ?? 0);
    const end = Math.min(wav.length-1,Number(range?.[2] || wav.length-1));
    await route.fulfill({body:wav.subarray(start,end+1),contentType:"audio/wav", status:range ? 206 : 200,
      headers:{"access-control-allow-origin":"*","accept-ranges":"bytes",
        ...(range ? {"content-range":`bytes ${start}-${end}/${wav.length}`} : {})}});

  });
  await seedWorkspaceRecovery(page,session.row.session_id);
  await page.goto("/");
  await page.getByRole("button",{name:"放大图片 界面细节"}).click();
  const dialog = page.getByRole("dialog",{name:"界面细节"});
  await dialog.getByLabel("放大",{exact:true}).click();
  await expect(dialog.locator("output")).toHaveText("2×");
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  expect(requests).toBe(0);
  await page.getByText("加载音频").click();
  await page.getByText("0:01 · 第 1 秒").click();
  expect(requests).toBeGreaterThan(0);
  await expect(page.locator("audio")).toHaveJSProperty("paused",true);
  await expect(page.locator("audio")).toHaveJSProperty("currentTime",1);
  await page.getByText("追问当前片段").click();
  await expect(page.getByLabel("输入学习问题")).toHaveValue(/声音示例.*1.00 秒/);
});
