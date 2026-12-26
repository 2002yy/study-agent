import { expect, test, type Page } from "@playwright/test";
import { installApiFixture } from "../api-fixture";
import { noHorizontalOverflow } from "../journey-metrics";

async function openExamples(page: Page) {
  const fixture = await installApiFixture(page);
  await page.goto("/");
  const input = page.getByLabel("输入学习问题");
  await input.fill("请慢一点。");
  await page.getByRole("button", {name:"更多对话操作"}).click();
  await page.getByRole("button", {name:"交互范例"}).click();
  const dialog = page.getByRole("dialog", {name:"交互范例"});
  const frame = dialog.frameLocator("iframe").frameLocator("iframe");
  return {dialog, frame, fixture, input};
}

test("Java example keeps aliases, reassignments and output consistent in both orders", async ({page}, info) => {
  const {dialog, frame, fixture, input} = await openExamples(page);
  const step = frame.getByRole("button", {name:"下一步"});
  await expect(frame.locator("#nA")).toHaveText("n = 1");
  await expect(frame.locator("#second")).toBeHidden();
  await expect(frame.locator("#fromP")).toHaveAttribute("d", /C/);
  await expect(dialog.locator("iframe")).toHaveAttribute("sandbox","allow-scripts");
  expect(await frame.locator("body").evaluate(body=>body.scrollWidth<=body.clientWidth)).toBe(true);
  await page.screenshot({path:info.outputPath("java.png"),animations:"disabled"});
  await step.click();
  await expect(frame.locator("#nA")).toHaveText("n = 2");
  await step.click();
  await expect(frame.locator("#nB")).toHaveText("n = 9");
  await expect(frame.locator("#nA")).toHaveText("n = 2");
  await frame.getByRole("button",{name:"上一步"}).click();
  await expect(frame.locator("#second")).toBeHidden();
  await step.click();
  await step.click();
  await expect(frame.locator("#value")).toHaveText("2");
  await expect(frame.locator("#p")).toBeHidden();
  await frame.getByRole("button",{name:"交换顺序"}).click();
  await expect(frame.locator("#second")).toBeHidden();
  await step.click();
  await step.click();
  await expect(frame.locator("#nA")).toHaveText("n = 1");
  await expect(frame.locator("#nB")).toHaveText("n = 2");
  await step.click();
  await expect(frame.locator("#value")).toHaveText("1");
  await dialog.getByRole("button",{name:"带着当前状态继续问"}).click();
  await expect(dialog).toBeHidden();
  await expect(input).toHaveValue(/请慢一点。[\s\S]*p = new Box\(9\); p.n = 2;[\s\S]*打印了 1/);
  await expect(input).toBeFocused();
  expect(fixture.chatAttempts).toBe(0);
  expect(fixture.unexpectedApiPaths).toEqual([]);
});

test("spring links force, velocity, amplitude and phase without a chat request", async ({page},info) => {
  const {dialog, frame, fixture, input} = await openExamples(page);
  const spring = dialog.getByRole("button",{name:"弹簧振子"});
  const top = (await spring.boundingBox())!.y;
  await spring.click();
  await expect(spring).toHaveAttribute("aria-pressed","true");
  await expect(frame.locator("#x")).toHaveText("4.0cm");
  await expect(frame.locator("#f")).toHaveText("-0.099N");
  await expect(frame.locator("#v")).toHaveText("-10.9cm/s");
  expect(Math.abs((await spring.boundingBox())!.y - top)).toBeLessThan(1);
  await page.screenshot({path:info.outputPath("spring.png"),animations:"disabled"});
  const phase=frame.locator("#phase");
  const rail = frame.locator("#rail");
  await rail.scrollIntoViewIfNeeded();
  const box = (await rail.boundingBox())!;
  const ball = (await frame.locator("#ball").boundingBox())!;
  await page.mouse.move(ball.x+ball.width/2, ball.y+ball.height/2);
  await page.mouse.down();
  await page.mouse.move(box.x+box.width/2, box.y+box.height/2,{steps:8});
  await page.mouse.up();
  await expect.poll(async()=>Math.abs(Number(await phase.inputValue())-90)).toBeLessThan(2);
  await frame.locator("#plot").click({position:{x:10,y:40}});
  await expect.poll(async()=>Number(await phase.inputValue())).toBeLessThan(3);
  await frame.locator("#middle").click();
  await expect(frame.locator("#x")).toHaveText("0.0cm");
  await expect(frame.locator("#f")).toHaveText("0.000N");
  await expect(frame.locator("#v")).toHaveText("-12.6cm/s");
  await frame.locator("#amplitude").fill("10");
  await phase.fill("180");
  await expect(frame.locator("#v")).toHaveText("0.0cm/s");
  await expect(frame.locator("#f")).toHaveText("0.247N");
  await frame.locator("#play").click();
  await expect.poll(async()=>Number(await phase.inputValue())).toBeGreaterThan(180);
  await frame.locator("#play").click();
  await expect(frame.locator("#play")).toHaveText("播放");
  await frame.locator("#reset").click();
  await expect(phase).toHaveValue("60");
  expect(await frame.locator("body").evaluate(body=>body.scrollWidth<=body.clientWidth)).toBe(true);
  expect(await noHorizontalOverflow(page)).toBe(true);
  await dialog.getByText("查看 HTML 源码").click();
  await expect(dialog.locator("pre code")).toContainText("function vector");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(input).toHaveValue("请慢一点。");
  await expect(page.getByRole("button", {name:"更多对话操作"})).toBeFocused();
  await page.getByRole("button",{name:"更多对话操作"}).click();
  await page.getByRole("button",{name:"交互范例"}).click();
  await dialog.getByRole("button",{name:"弹簧振子"}).click();
  await frame.locator("#middle").click();
  await dialog.getByRole("button",{name:"带着当前状态继续问"}).click();
  await expect(input).toHaveValue(/相位 90°[\s\S]*为什么弹力为零，速率却最大/);
  await expect(input).not.toHaveValue(/"controls"|[{}]/);
  expect(fixture.chatAttempts).toBe(0);
  expect(fixture.unexpectedApiPaths).toEqual([]);
});

for (const [prompt, tab] of [
  ["模拟一盘象棋", "中国象棋"],
  ["游戏分支攻略", "游戏攻略"],
  ["电影解读 PPT", "影视解读"],
]) {
  test("local lesson " + tab, async ({page}, info) => {
    const fixture = await installApiFixture(page);
    await page.goto("/");
    const input = page.getByLabel("输入学习问题");
    await input.fill(prompt);
    await page.getByRole("button", {name:"打开本地范例 · "+tab}).click();
    const dialog = page.getByRole("dialog", {name:"交互范例"});
    const frame = dialog.frameLocator("iframe").frameLocator("iframe");
    const output = process.env.LESSON_OUTPUT;
    const shot = async (id: string) => {
      expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth+1)).toBe(true);
      if (output) await dialog.screenshot({path:output+"/"+info.project.name+"-"+id+".png"});
    };
    if (tab === "中国象棋") {
      await expect(frame.locator("#board button")).toHaveCount(90);
      await expect(frame.locator("#board b")).toHaveCount(32);
      const openingMoves = await frame.locator("#board").evaluate(board => {
        const cells = Array.from(board.querySelectorAll("button"));
        let count = 0;
        for (const cell of cells.filter(c => c.classList.contains("red"))) {
          cell.click();
          count += board.querySelectorAll(".target").length;
          cell.click();
        }
        return count;
      });
      expect(openingMoves).toBe(44);
      await frame.locator("#sq70").click();
      await expect(frame.locator("#sq67")).toHaveClass(/target/);
      await shot("chess");
      await frame.locator("#sq7").click();
      await expect(frame.locator("#sq7")).toHaveText("炮");
      await expect(frame.locator("#board b")).toHaveCount(31);
      await frame.getByText("悔棋").click();
      await frame.locator("#sq70").click();
      await frame.locator("#sq67").click();
      await expect(frame.locator("#status")).toContainText("黑方走棋");
      await frame.locator("#sq1").click();
      await frame.locator("#sq20").click();
      await frame.getByText("悔棋").click();
      await expect(frame.locator("#sq1")).toHaveText("马");
      await frame.locator("#sq7").click();
      await frame.locator("#sq24").click();
      await expect(frame.getByRole("button",{name:"下一手"})).toBeDisabled();
      await frame.getByText("示范开局").click();
      await expect(frame.locator("#log button")).toHaveCount(7);
      await frame.getByRole("button",{name:"下一手"}).click();
      await expect(frame.locator("#sq67")).toHaveText("炮");
      await dialog.getByRole("button",{name:"带着当前状态继续问"}).click();
      await expect(input).toHaveValue(/模拟一盘象棋[\s\S]*黑方走棋/);
    } else if (tab === "游戏攻略") {
      await frame.getByText("南桥",{exact:true}).click();
      await frame.getByText("水闸",{exact:true}).first().click();
      await expect(frame.getByRole("button",{name:/系绳救人/})).toBeDisabled();
      await frame.getByText("速通",{exact:true}).click();
      await expect(frame.locator("#scene")).toHaveText("电动撤离");
      await frame.getByText("起航",{exact:true}).click();
      await expect(frame.locator("#stats")).toContainText("剩 6 分钟");
      await frame.getByText("旧船坞",{exact:true}).click();
      await frame.getByRole("button",{name:/沿防波堤/}).click();
      await frame.getByText("比较策略").click();
      await expect(frame.locator("#compare")).toBeInViewport();
      await shot("route");
      await frame.getByRole("button",{name:/系绳救人/}).click();
      await expect(frame.locator("#scene")).toHaveText("全员撤离");
      await dialog.getByRole("button",{name:"带着当前状态继续问"}).click();
      await expect(input).toHaveValue(/游戏分支攻略[\s\S]*旧船坞[\s\S]*救援[\s\S]*剩 0 分钟/);
    } else {
      await dialog.getByText("下一页").click();
      await expect(dialog.getByText("空座位留给谁？")).toBeVisible();
      await dialog.getByRole("button",{name:/第5页/}).click();
      await dialog.getByText("还会回来",{exact:true}).click();
      await expect(dialog.getByText("她还会回来",{exact:true})).toBeVisible();
      await shot("film");
      const download = page.waitForEvent("download");
      await dialog.getByRole("button",{name:"下载 PPTX"}).click();
      const file = await download;
      expect(file.suggestedFilename()).toMatch(/\.pptx$/);
      expect(await file.failure()).toBeNull();
      if (output) await file.saveAs(output+"/"+info.project.name+".pptx");
      await dialog.getByRole("button",{name:/追问本页/}).click();
      await expect(input).toHaveValue(/电影解读 PPT[\s\S]*她还会回来/);
    }
    expect(fixture.unexpectedApiPaths).toEqual([]);
    expect(await noHorizontalOverflow(page)).toBe(true);
  });
}
