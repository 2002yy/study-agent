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

test("cache replays the same trace with a different mapping",async ({page},info)=>{
  const {dialog,frame,input,fixture}=await openExamples(page);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button",{name:"更多对话操作"})).toBeFocused();
  await page.getByRole("button",{name:"更多对话操作"}).click();
  await page.getByRole("button",{name:"交互范例"}).click();
  await dialog.getByRole("button",{name:"CPU 缓存"}).click();
  await frame.getByText("0x04",{exact:true}).click();
  await expect(frame.locator("#metrics")).toContainText("0 / 3");
  await frame.getByText("两路组相联",{exact:true}).click();
  await expect(frame.locator("#metrics")).toContainText("1 / 3");
  await frame.getByText("0x80",{exact:true}).click();
  await expect(frame.locator("#result")).toContainText("淘汰块 0");
  if(process.env.LESSON_OUTPUT) await dialog.screenshot({path:process.env.LESSON_OUTPUT+"/"+info.project.name+"-cache.png"});
  await frame.getByText("换访问序列").click();
  await frame.getByText("0x1C",{exact:true}).click();
  await expect(frame.locator("#metrics")).toContainText("6 / 8");
  await frame.getByText("上一步").click();
  await expect(frame.locator("#metrics")).toContainText("5 / 7");
  await dialog.getByRole("button",{name:"带着当前状态继续问"}).click();
  expect(fixture.chatAttempts).toBe(0);
  expect(fixture.unexpectedApiPaths).toEqual([]);
  await expect(input).toHaveValue(/两路组相联 LRU.*已执行 7 步/);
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
      await frame.getByText("烈焰谷",{exact:true}).click();
      await frame.getByText("龙巢",{exact:true}).first().click();
      await expect(frame.getByRole("button",{name:/与赤龙结契/})).toBeDisabled();
      await frame.getByText("破阵",{exact:true}).click();
      await expect(frame.locator("#scene")).toHaveText("夺冠速通");
      await frame.getByText("营地",{exact:true}).click();
      await expect(frame.locator("#stats")).toContainText("剩 6 回合");
      await frame.getByText("星辉殿",{exact:true}).click();
      await frame.getByRole("button",{name:/施放护盾/}).click();
      await frame.getByText("比较策略").click();
      await expect(frame.locator("#compare")).toBeInViewport();
      await shot("route");
      await frame.getByRole("button",{name:/与赤龙结契/}).click();
      await expect(frame.locator("#scene")).toHaveText("龙骑士");
      await dialog.getByRole("button",{name:"带着当前状态继续问"}).click();
      await expect(input).toHaveValue(/游戏分支攻略[\s\S]*星辉殿[\s\S]*结契[\s\S]*剩 0 回合/);
    } else {
      await dialog.getByText("下一页").click();
      await expect(dialog.getByText("剧情简介", {exact:true})).toBeVisible();
      await expect(dialog.getByText(/七年前.*望舒号.*逐光号/)).toBeVisible();
      await expect(dialog.getByText("他船应答")).toHaveCount(0);
      await shot("synopsis");
      await dialog.getByText("下一页").click();
      await expect(dialog.getByText("远景藏起了比例尺")).toBeVisible();
      await dialog.getByRole("button",{name:/第6页/}).click();
      await dialog.getByText("他船应答",{exact:true}).click();
      await expect(dialog.getByText("另一艘船在应答",{exact:true})).toBeVisible();
      await shot("film");
      const download = page.waitForEvent("download");
      await dialog.getByRole("button",{name:"下载 PPTX"}).click();
      const file = await download;
      expect(file.suggestedFilename()).toMatch(/\.pptx$/);
      expect(await file.failure()).toBeNull();
      if (output) await file.saveAs(output+"/"+info.project.name+".pptx");
      await dialog.getByRole("button",{name:/追问本页/}).click();
      await expect(input).toHaveValue(/电影解读 PPT[\s\S]*第6页[\s\S]*另一艘船在应答/);
    }
    expect(fixture.unexpectedApiPaths).toEqual([]);
    expect(await noHorizontalOverflow(page)).toBe(true);
  });
}
