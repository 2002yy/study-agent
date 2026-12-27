import { expect, test, type Page } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "../api-fixture";
import { noHorizontalOverflow } from "../journey-metrics";

async function showAnswer(page: Page, answer: string) {
  const session = makeLearningSession();
  const question = "二分查找终于写对了！可我还是不太明白，为什么找到了还不能停？";
  session.detail.messages[0].content = question;
  session.detail.messages[1].content = answer;
  Object.assign(session.detail.turns[0], {user_message: question, assistant_message: answer});
  const fixture = await installApiFixture(page, {session});
  await seedWorkspaceRecovery(page, session.row.session_id);
  await page.addInitScript(() => Object.defineProperty(navigator, "clipboard", {
    value: {writeText: async (source: string) => { document.documentElement.dataset.copied = source; }},
  }));
  await page.goto("/");
  return fixture;
}

const diagram = `<svg viewBox="0 0 540 152" xmlns="http://www.w3.org/2000/svg">
  <title>三个相邻的 5，先遇到的是中间那个</title>
  <desc>从下标 3 继续向左查找，下标 2 才是第一个 5。</desc>
  <rect width="540" height="152" fill="#f7f9fc"/>
  <g font-family="Microsoft YaHei, sans-serif" text-anchor="middle">
    <path d="M270 52 V36 Q270 26 260 26 H212 Q202 26 202 36 V49 M195 42 L202 49 L209 42" fill="none" stroke="#4572b7" stroke-width="2.5" stroke-linecap="round"/>
    ${[1,3,5,5,5,8,9].map((value, i) => `<g transform="translate(${i * 68 + 66} 82)">
      <rect x="-29" y="-26" width="58" height="52" rx="11" fill="${i===2?"#246652":i===3?"#dceaff":"white"}" stroke="${i===3?"#85a7de":"#d7e1ea"}"/>
      <text y="9" font-size="26" font-weight="600" fill="${i===2?"white":"#223755"}">${value}</text>
    </g>`).join("")}
    <text x="177" y="135" font-size="22" fill="#23624b">第一个</text>
    <text x="291" y="135" font-size="22" fill="#31548e">先遇到</text>
  </g>
</svg>`;

test("static answer SVG zooms, returns focus and copies only its markup", async ({page}, info) => {
  const fixture = await showAnswer(page, [
    "找到了当然可以停，前提是你只想找**任意一个 5**。",
    "### 如果要找第一个呢？",
    "看这排数。你先碰到了蓝色的 5，可它左边还有一个。",
    "```svg\n" + diagram + "\n```",
    "先记下蓝色的位置，再把右边界移到它左边。这样，哪怕接下来一个 5 都找不到，手里也还有答案。",
  ].join("\n\n"));
  const open = page.getByRole("button", { name:/放大查看三个相邻/ });
  await expect(open).toBeVisible();
  await open.locator("img").evaluate((image: HTMLImageElement) => image.decode());
  await page.evaluate(() => document.fonts.ready);
  const column = (await page.locator(".markdown-message").filter({has: open}).boundingBox())!;
  const preview = (await open.boundingBox())!;
  expect(preview.width).toBeCloseTo(Math.min(column.width, 480), 0);
  expect(preview.x + preview.width / 2).toBeCloseTo(column.x + column.width / 2, 0);
  expect(preview.height).toBeLessThan(140);
  const heading = page.locator(".markdown-message > h3");
  await expect(page.locator(".app-shell")).toHaveAttribute("data-typography", "balanced");
  await expect(heading).toHaveCSS("font-family", /Serif|STSong/);
  await expect(page.locator(".markdown-message > p").first()).toHaveCSS("font-family", /Noto Sans SC/);
  await page.screenshot({path:info.outputPath("inline.png"), animations:"disabled"});
  await open.focus();
  await page.keyboard.press("Enter");
  const viewer = page.getByRole("dialog", {name:/三个相邻/});
  const initial = (await viewer.locator("img").boundingBox())!;
  if (column.width > 480) expect(initial.width).toBeGreaterThan(preview.width);
  await viewer.getByRole("button", {name:"放大", exact:true}).click();
  await expect(viewer.getByText("150%")).toBeVisible();
  expect((await viewer.locator("img").boundingBox())!.width).toBeGreaterThan(initial.width * 1.45);
  await viewer.getByRole("button", {name:"适应窗口"}).click();
  await page.keyboard.press("Escape");
  await expect(open).toBeFocused();
  await page.getByText("查看 SVG 源码").click();
  await page.getByRole("button", {name:"复制 SVG 源码"}).click();
  expect((await page.locator("html").getAttribute("data-copied"))?.trim()).toBe(diagram);
  // Simulate changing the reading preference from a second tab.
  await page.evaluate(() => {
    const key = "study-agent:typography:v1";
    localStorage.setItem(key, "sans");
    window.dispatchEvent(new StorageEvent("storage", { key, newValue: "sans" }));
  });
  await expect(heading).toHaveCSS("font-family", /Noto Sans SC/);
  expect(await noHorizontalOverflow(page)).toBe(true);
  expect(fixture.chatAttempts).toBe(0);
});

const html = `<style>
  #cells{display:grid;grid-template-columns:repeat(7,1fr);gap:clamp(3px,1vw,10px);margin-bottom:16px}
  .cell{text-align:center;color:#718195;font-variant-numeric:tabular-nums}
  b{display:block;font-size:clamp(18px,4vw,24px);border-radius:10px;padding:8px 0;background:#f1f4f8;color:#69798b}
  .live b{background:#e1edff;color:#254f88}
  .found b{background:#256550;color:white}
  .current b{outline:2px solid #28568e;outline-offset:1px}
  output{display:block;font-size:16px;color:#22374b}
  footer{display:flex;align-items:center;gap:8px;margin-top:18px;flex-wrap:wrap}
  button{color:#2d4b6d;border:none;background:#eaf2fc;padding:5px 14px;border-radius:10px}
  button:disabled{opacity:.5} #next{background:#284e80;color:white} #step{margin-right:auto;color:#576577}
  @media(max-width:340px){button{padding:4px 9px}}
</style>
<div id="cells"></div><output></output>
<footer><span id="step"></span><button id="prev">上一步</button><button id="next">下一步</button></footer>
<script>
  const a=[1,3,5,5,5,8,9], frames=[];
  let left=0,right=a.length-1,hit=-1,i=0;
  while(left<=right){
    const mid=Math.floor((left+right)/2);
    if(a[mid]===5)hit=mid;
    frames.push({left,right,hit,mid});
    if(a[mid]>=5)right=mid-1;else left=mid+1;
  }
  frames.push({left,right,hit,mid:-1});
  function draw(){
    const {left,right,hit,mid}=frames[i];
    const boxes=document.querySelector('#cells');
    boxes.replaceChildren(...a.map((x,j)=>{
      const el=document.createElement('div');
      el.className='cell '+(j===hit?'found':j>=left&&j<=right?'live':'');
      if(j===mid)el.classList.add('current');
      const n=document.createElement('b');n.textContent=x;el.append(n,String(j));return el;
    }));
    const note=mid<0?'左边已找完。第一个 5 的下标是 '+hit+'。':
      a[mid]===5?'下标 '+mid+' 是 5。先记下它，再往左找。':'下标 '+mid+' 是 '+a[mid]+'，比 5 小。接下来只看它右边的数。';
    document.querySelector('output').textContent=note;
    document.querySelector('#step').textContent=(i+1)+' / '+frames.length;
    document.querySelector('#prev').disabled=i===0;
    document.querySelector('#next').disabled=i===frames.length-1;
    window.studyUI.setState({步骤:i+1,候选下标:hit,观察:note});
  }
  document.querySelector('#prev').onclick=()=>{i--;draw()};
  document.querySelector('#next').onclick=()=>{i++;draw()};
  draw();
</script>`;

test("HTML source inspection preserves the running example and draft state", async ({page}, info) => {
  const card = {type:"interactive",id:"first-five",revision:1,title:"找到第一个 5",
    summary:"绿底是暂存的答案，蓝框标出正在比较的数。下方的小字是下标。",html};
  const fixture = await showAnswer(page, "你要找的是最左边那个 5。试着走几步，看看暂存的答案会变几次。\n\n```study-ui\n"+JSON.stringify(card)+"\n```");
  const region = page.getByRole("region",{name:card.title,exact:true});
  const demo = region.frameLocator("iframe").frameLocator("iframe");
  await expect(demo.locator("output")).toContainText("下标 3");
  await expect(demo.locator(".current")).toHaveText("53");
  await expect(region.getByText("检查排版",{exact:true})).toBeHidden();
  await demo.locator("#next").click();
  await expect(demo.locator("output")).toContainText("下标 1");
  await expect(demo.locator(".current")).toHaveText("31");
  await region.scrollIntoViewIfNeeded();
  await page.screenshot({path:info.outputPath("demo.png"),animations:"disabled"});
  await region.getByRole("button", {name:"更多交互操作"}).click();
  await region.getByText("查看 HTML 源码").click();
  await region.getByRole("button",{name:"复制 HTML 源码"}).click();
  expect(await page.locator("html").getAttribute("data-copied")).toBe(html);
  await region.getByText("查看 HTML 源码").click();
  await expect(demo.locator("output")).toContainText("下标 1");
  await demo.locator("#next").click();
  await demo.locator("#next").click();
  await expect(demo.locator("output")).toContainText("第一个 5 的下标是 2");
  await region.getByRole("button",{name:"带着当前状态继续问"}).click();
  await expect(page.getByLabel("输入学习问题")).toHaveValue(/"候选下标":2/);
  expect(fixture.chatAttempts).toBe(0);
  expect(await noHorizontalOverflow(page)).toBe(true);
});
