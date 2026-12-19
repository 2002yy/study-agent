import { expect, test } from "@playwright/test";
import { installApiFixture, makeLearningSession, seedWorkspaceRecovery } from "../api-fixture";

// Replay the exact fragment in the outgoing turn as a deterministic provider.
// This verifies prompt transport, the sandbox and draft state, not model quality.
for (const [kind, question] of [
  ["steps","逐行演示 x = 2、x += 3、x *= 2，带我看变量变化"],
  ["motion","做个可交互的弹簧振子，拖动滑块看位移"],
  ["brief","晚安"],
] as const) {
  test(`turn-specific presentation · ${kind}`,async ({page},info)=>{
    const session=makeLearningSession();
    session.row.title=kind==="motion"?"弹簧振子的位移":kind==="steps"?"变量的变化":"日常对话";
    await installApiFixture(page,{session});
    await seedWorkspaceRecovery(page,session.row.session_id);
    await page.addInitScript(({sessionId})=>{
      const nativeFetch=window.fetch.bind(window);
      const calls:string[]=[];
      Object.assign(window,{presentationCalls:calls});
      window.fetch=async (input,init)=>{
        if(!String(input instanceof Request?input.url:input).endsWith("/chat/stream")||init?.method!=="POST")return nativeFetch(input,init);
        const body=JSON.parse(String(init.body));
        const prompt=JSON.parse(body.conversation_instruction.replace("__STUDY_AGENT_TURN_CONTEXT_V1__","")).turn_context;
        calls.push(prompt);
        const html=prompt.match(/<div class="sa-(?:panel|pair)[^"]*">[\s\S]*?<\/script>/)?.[0];
        const card={type:"interactive",id:"example",revision:1,html,
          title:html?.includes("rows[i]")?"三行代码里的 x":"从相位读出位移",
          summary:html?.includes("rows[i]")?"高亮行刚刚执行完，观察 x 的值。":"拖动相位滑块，观察小球相对平衡位置的位移。"};
        const reply=html?"```study-ui\n"+JSON.stringify(card)+"\n```":"晚安。";
        const meta={session_id:sessionId,turn_id:"example-turn"};
        const events=[["session",meta],["token",{text:reply}],["done",{...meta,reply}]];
        return new Response(events.map(([event,data])=>"event: "+event+"\ndata: "+JSON.stringify(data)+"\n\n").join(""),
          {headers:{"Content-Type":"text/event-stream"}});
      };
    },{sessionId:session.row.session_id});
    await page.goto("/");
    await expect(page.getByText("我们已经确认每轮会缩小搜索区间。",{exact:true})).toBeVisible();
    const input=page.getByLabel("输入学习问题");
    await input.fill(question);
    await page.getByRole("button",{name:"发送",exact:true}).click();
    const calls=()=>page.evaluate(()=>(window as unknown as {presentationCalls:string[]}).presentationCalls);
    await expect.poll(async()=>(await calls()).length).toBe(1);
    const [prompt]=await calls();
    if(kind==="brief"){
      await expect(page.getByText("晚安。",{exact:true})).toBeVisible();
      expect(prompt).not.toContain("study-ui");
      await expect(page.locator("iframe")).toHaveCount(0);
      return;
    }
    const card=page.getByRole("region",{name:kind==="steps"?"三行代码里的 x":"从相位读出位移",exact:true});
    const frame=card.frameLocator("iframe").frameLocator("iframe");
    await expect(card.locator("iframe")).toHaveAttribute("sandbox","allow-scripts");
    if(kind==="steps"){
      await expect(frame.locator("#value")).toContainText("x = 2");
      await frame.locator("#next").click();
      await expect(frame.locator("#value")).toContainText("x = 5");
      await expect(frame.locator("mark")).toHaveText("x += 3");
      await frame.locator("#back").click();
      await expect(frame.locator("#value")).toContainText("x = 2");
      await frame.locator("#next").click();
      await frame.locator("#next").click();
      await expect(frame.locator("#value")).toContainText("x = 10");
      await expect(frame.locator("#next")).toHaveText("再走一遍");
      await expect(frame.locator("#bars > span")).toHaveText(["2","5","10"]);
      await expect(frame.locator("#bars [aria-current]")).toHaveText("10");
      const layout = await frame.locator(".sa-pair").evaluate(n=>{
        const [a,b] = Array.from(n.children,child=>child.getBoundingClientRect());
        return {width:n.clientWidth, sideBySide:a.right<=b.left && a.top===b.top,
          stacked:a.bottom<=b.top && a.left===b.left};
      });
      expect(layout.width<502 ? layout.stacked : layout.sideBySide).toBe(true);
    }else{
      await expect(frame.locator("#readout")).toContainText("4.0 cm");
      const drift = await frame.locator(".sa-axis").evaluate(panel=>{
        const plot = panel.querySelector("svg")!.getBoundingClientRect();
        return Array.from(panel.querySelectorAll("span"), (label,i)=>{
          const box=label.getBoundingClientRect();
          const tick=plot.left+plot.width*[0.1,0.5,0.9][i];
          return Math.abs(box.left+box.width/2-tick);
        });
      });
      expect(drift).toHaveLength(3);
      expect(Math.max(...drift)).toBeLessThan(1);
      await frame.locator("#phase").fill("180");
      await expect(frame.locator("#dot")).toHaveAttribute("cx","20");
      await expect(frame.locator("#coil")).toHaveAttribute("d",/L20 34$/);
      await expect(frame.locator("#readout")).toContainText("-8.0 cm");
      await expect(frame.locator("#distance")).toHaveAttribute("d","M100 65H20");
      await card.getByRole("button",{name:"重置",exact:true}).click();
      await expect(frame.locator("#phase")).toHaveValue("60");
    }
    expect(await frame.locator("body").evaluate(b=>b.scrollWidth<=b.clientWidth)).toBe(true);
    const more=card.getByRole("button",{name:"更多交互操作"});
    await expect(card.getByText("查看 HTML 源码")).toBeHidden();
    await more.press("Enter");
    await expect(card.getByText("查看 HTML 源码")).toBeVisible();
    await more.press("Enter");
    await expect(card.getByText("查看 HTML 源码")).toBeHidden();
    await more.evaluate(button=>button.blur());
    await page.mouse.move(0,0);
    await card.scrollIntoViewIfNeeded();
    if ((page.viewportSize()?.width ?? 0) >= 768) {
      await card.screenshot({path:info.outputPath(kind+"-card.png"),animations:"disabled"});
    }
    await page.screenshot({path:info.outputPath(kind+".png"),animations:"disabled"});
    await card.getByRole("button",{name:"带着当前状态继续问"}).click();
    await expect(input).toHaveValue(kind==="steps"?/"x":10/:/"angle":60/);
    expect((await calls()).length).toBe(1);
  });
}
