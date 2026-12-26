// Build first with vite build --outDir test-results/sweep-build.
// Each path starts in an isolated context. No network, native dialogs or real clipboard.
import {test, expect, type Page} from "@playwright/test";
import {writeFile} from "node:fs/promises";
import {resolve} from "node:path";
import {installApiFixture, makeLearningSession, seedWorkspaceRecovery, FIRST_QUESTION, FIRST_REPLY} from "./api-fixture";

const selector = 'button,[role="button"],[role="tab"],[role="menuitem"],[role="switch"],input[type="checkbox"],summary';
const origin = "http://sweep.invalid";
async function observe(page:Page) {
  return page.evaluate(sel => {
    const modal = document.querySelector('[role="dialog"][aria-modal="true"]');
    const controls = Array.from(document.querySelectorAll<HTMLElement>(sel)).map((b,i) => {
      const label = b.getAttribute("aria-label") || b.title || b.textContent?.trim() ||
        b.closest("label")?.innerText || b.querySelector("svg")?.getAttribute("class") || "?";
      const key = [b.tagName, b.classList[0] || "", label.trim().replace(/\s+/g," ").slice(0,60)].join("|");
      return {key,i,disabled:b.matches(':disabled,[aria-disabled="true"]'),
        shown:(!modal || modal.contains(b)) &&
          (!b.classList.contains("slide-over-backdrop") || document.elementFromPoint(4,4)===b) &&
          b.checkVisibility({visibilityProperty:true}) &&
          !Array.from(document.querySelectorAll("details:not([open])")).some(d=>d.contains(b) && !d.querySelector(":scope > summary")?.contains(b)) &&
          !b.closest('[inert],[aria-hidden="true"]') && b.offsetWidth>1 && b.offsetHeight>1};
    }).filter(c=>c.shown);
    const state = JSON.stringify([location.href,document.body.innerText,Array.from(document.querySelectorAll("details")).map(d=>d.open),document.activeElement?.className,
      Array.from(document.querySelectorAll("textarea,input,button,summary")).map(b=>[
        (b as HTMLInputElement).value,(b as HTMLInputElement).checked,b.className,
        b.getAttribute("aria-pressed"),b.getAttribute("aria-expanded"),b.getAttribute("aria-selected")])]);
    return {controls,state, overflow:document.documentElement.scrollWidth-innerWidth};
  },selector);
}

type Route = {seed:string; path:string[]};
test("explore reachable controls",async ({browser,isMobile,viewport},info)=>{
  const queue:Route[] = ["returning","new","answered","draft","search"].map(seed=>({seed,path:[]}));
  const seen = new Set<string>();
  const disabled = new Set<string>();
  const rows: Array<Route & {failure?:string; errors:string[]; changed?:boolean; events?:string[]; overflow?:number; unhandled?:string[]}> = [];
  const output = info.outputPath("audit.json");
  const build = resolve("test-results/sweep-build");
  while(queue.length && rows.length<350) {
    const {seed,path}=queue.shift()!;
    const context=await browser.newContext({viewport:viewport!,isMobile,hasTouch:isMobile,
      reducedMotion:"reduce",serviceWorkers:"allow",acceptDownloads:false});
    const page=await context.newPage();
    const events:string[]=[], errors:string[]=[];
    try {
      await context.route("**/*",r=>r.abort());
      await page.addInitScript(()=>{
        if(window.top!==window)return;
        Object.defineProperty(navigator,"clipboard",{value:{writeText:async()=>{window.dispatchEvent(new Event("mock-copy"));}}});
        window.addEventListener("mock-copy",()=>console.log("mock-copy"));
      });
      const session=makeLearningSession();
      const fixture=await installApiFixture(page,seed==="returning"?{session}:{});
      if(seed==="returning") await seedWorkspaceRecovery(page,session.row.session_id);
      await page.route("**/*",async r=>{
        const req=r.request(), u=new URL(req.url());
        if(u.origin!==origin) return r.abort();
        if(u.href===origin+"/" && req.isNavigationRequest())
          return r.fulfill({path:resolve(build,"index.html")});
        if(/^\/assets\/[\w.-]+\.(js|css|woff2|svg|png)$/.test(u.pathname))
          return r.fulfill({path:resolve(build,u.pathname.slice(1))});
        if(["fetch","xhr"].includes(req.resourceType()) || /^\/assets\/avatars\/\w+\.png$/.test(u.pathname))
          return r.fallback();
        events.push("blocked "+u.pathname);
        return r.abort();
      });
      page.on("pageerror",err=>errors.push(err.message.slice(0,180)));
      page.on("download",()=>events.push("download"));
      page.on("filechooser",()=>events.push("file"));
      page.on("console",msg=>{if(msg.text()==="mock-copy") events.push("copy");});
      page.on("dialog",async d=>{events.push("dialog");await d.dismiss();});
      page.on("request",r=>{if(["xhr","fetch"].includes(r.resourceType())) events.push(r.method()+" "+new URL(r.url()).pathname);});
      await page.goto(origin);
      await page.getByLabel("输入学习问题").waitFor({timeout:6000});
      if(seed==="returning") await expect(page.getByText("我们已经确认每轮会缩小搜索区间。",{exact:true})).toBeVisible();
      if(seed==="draft" || seed==="search"){
        if(seed==="search") await page.getByRole("button",{name:"搜索",exact:true}).click();
        await page.getByLabel("输入学习问题").fill(FIRST_QUESTION);
      }
      if(seed==="answered"){
        const field=page.getByLabel("输入学习问题");
        await field.fill(FIRST_QUESTION);
        const sent=page.waitForRequest(r=>new URL(r.url()).pathname==="/chat/stream",{timeout:5000});
        await field.press("Enter");
        const payload=(await sent).postDataJSON();
        expect(payload.turn_id).toMatch(/^turn_[0-9a-f-]{36}$/);
        expect(payload.operation_id).toMatch(/^op_[0-9a-f-]{36}$/);
        await expect(page.getByText(FIRST_REPLY,{exact:true})).toBeVisible();
      }
      await page.waitForTimeout(80);
      let view=await observe(page);
      for(const key of path){
        const target=view.controls.find(b=>b.key===key&&!b.disabled);
        if(!target) throw Error("missing "+key);
        events.length=0;
        fixture.unexpectedApiPaths.length=0;
        const button=page.locator(selector).nth(target.i);
        if(!isMobile && await button.evaluate(b=>!!b.closest(".session-sidebar-row-actions")))
          await button.locator("xpath=ancestor::article[1]").hover({timeout:6500});
        const opts={timeout:6500, position:key.includes("slide-over-backdrop")?{x:4,y:4}:undefined};
        if(isMobile) await button.tap(opts);
        else await button.click(opts);
        await page.waitForTimeout(110);
        const next=await observe(page);
        if(key==="BUTTON||取消重命名"){
          await expect(page.getByLabel("会话标题",{exact:true})).toHaveCount(0);
          // Mobile keeps the history drawer open after cancelling an edit.
          await expect(page.getByRole("dialog")).toHaveCount(isMobile ? 1 : 0);
          await expect(page.getByRole("button", {name:"重命名会话"}).first()).toBeVisible();
        }
        if(key===path[path.length-1]) rows.push({seed,path,changed:view.state!==next.state,events,errors,
          overflow:next.overflow,unhandled:fixture.unexpectedApiPaths.slice()});
        view=next;
      }
      for(const c of view.controls){
        if(c.disabled){disabled.add(c.key);continue;}
        if(seen.has(c.key))continue;
        seen.add(c.key);
        queue.push({seed,path:[...path,c.key]});
      }
    }catch(e){rows.push({seed,path,failure:String(e).slice(0,1400),errors});}
    finally{await context.close();}
    await writeFile(output,JSON.stringify({rows,disabled:[...disabled].filter(k=>!seen.has(k)),remaining:queue},null,2));
    if(rows.length%20<2)console.log(info.project.name,rows.length,queue.length);
  }
  expect(rows.length).toBeGreaterThan(10);
  expect(queue).toHaveLength(0);
  expect(rows.filter(row=>row.failure || row.errors.length || row.overflow)).toEqual([]);
});
