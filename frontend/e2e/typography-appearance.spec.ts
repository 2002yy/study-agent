import { expect, test } from "@playwright/test";
import { installApiFixture } from "./api-fixture";

test("reading fonts switch immediately and persist without a settings API write", async ({ page }, testInfo) => {
  await installApiFixture(page);
  const writes: string[] = [];
  const fonts = new Set<string>();
  page.on("request", request => {
    if (request.resourceType() === "font") fonts.add(request.url());
    if (request.method() !== "GET" && /settings/.test(new URL(request.url()).pathname)) writes.push(request.url());
  });
  await page.goto("/");
  await expect(page.locator(".app-shell")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  const optionalFamilies = () => page.evaluate(() => [...new Set(Array.from(document.fonts)
    .map(face => face.family.replace(/["']/g, ""))
    .filter(family => /^Noto Sans (JP|KR|Hebrew|Thai|Arabic|Devanagari) Variable$/.test(family)))].sort());
  expect(await optionalFamilies()).toEqual([]);
  expect([...fonts].some(url => url.includes("noto-sans-sc"))).toBe(true);
  expect([...fonts].some(url => /noto-sans-(jp|kr|hebrew|thai|arabic|devanagari)/.test(url))).toBe(false);
  const initial = await page.evaluate(() => performance.getEntriesByType("resource")
    .filter(entry => entry.name.includes(".woff2")).map(entry => (entry as PerformanceResourceTiming).encodedBodySize));
  testInfo.annotations.push({ type: "initial fonts", description: `${initial.length} requests, ${initial.reduce((a, b) => a + b, 0)} bytes` });
  if (!(await page.getByLabel("打开更多学习工具").filter({visible:true}).isVisible())) await page.getByLabel("打开会话历史").click();
  await page.getByLabel("打开更多学习工具").filter({visible:true}).click();
  await page.getByRole("menuitem", { name: /设置/ }).click();
  const settings = page.getByRole("region", { name: "阅读外观" });
  await expect(settings.locator(".type-specimen")).toHaveCount(6);
  await expect(settings.locator('[data-typography="balanced"] b')).toHaveCSS("font-family", /Noto Serif SC/);
  await expect(settings.locator('[data-typography="mono"]')).toHaveCSS("font-family", /JetBrains Mono/);
  await settings.getByRole("radio", { name: /统一黑体/ }).check();
  await expect(page.locator(".app-shell")).toHaveAttribute("data-typography", "sans");
  expect(await settings.locator(".typography-preview strong").evaluate(el => getComputedStyle(el).fontFamily)).toContain("Noto Sans SC");
  await settings.getByRole("radio", { name: /宋体阅读/ }).check();
  expect(await settings.locator(".typography-preview p").evaluate(el => getComputedStyle(el).fontFamily)).toContain("Noto Serif SC");
  const preview = settings.locator(".typography-preview");
  await preview.scrollIntoViewIfNeeded();
  expect(await optionalFamilies()).toEqual([]);
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("DOM.enable");
  await cdp.send("CSS.enable");
  const { root } = await cdp.send("DOM.getDocument");
  const renderedFaces = async (selector: string) => {
    const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector });
    const { fonts } = await cdp.send("CSS.getPlatformFontsForNode", { nodeId });
    return fonts.filter(face => face.isCustomFont && face.glyphCount > 0).map(face => face.familyName);
  };
  const activated: string[] = [];
  for (const [language, expected] of [
    ["zh-CN", "Noto Serif SC"], ["ja", "Noto Sans JP"], ["ko", "Noto Sans KR"],
    ["ar", "Noto Sans Arabic"], ["he", "Noto Sans Hebrew"], ["hi", "Noto Sans Devanagari"],
    ["th", "Noto Sans Thai"], ["en", "Source Serif 4"], ["ru", "Source Serif 4"], ["el", "Source Serif 4"],
  ]) {
    await settings.getByLabel("试读语言").selectOption(language);
    await expect(preview).toHaveAttribute("lang", language);
    await expect(preview).toHaveCSS("direction", ["ar", "he"].includes(language) ? "rtl" : "ltr");
    if (expected.startsWith("Noto Sans ")) activated.push(expected + " Variable");
    await expect.poll(optionalFamilies).toEqual(activated.sort());
    await page.evaluate(() => document.fonts.ready);
    await expect.poll(() => renderedFaces(".typography-preview p"), { message: language })
      .toContainEqual(expect.stringContaining(expected));
    expect(await preview.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    if (["zh-CN", "ar"].includes(language)) await settings.screenshot({ path: testInfo.outputPath(`fonts-${language}.png`) });
  }
  expect(await renderedFaces(".typography-preview code")).toContainEqual(expect.stringContaining("JetBrains Mono"));
  expect(await renderedFaces(".typography-options strong")).toContainEqual(expect.stringContaining("Noto Sans SC"));
  expect([...fonts].every(url => new URL(url).origin === new URL(page.url()).origin)).toBe(true);
  await cdp.detach();
  await page.getByRole("button", { name: "关闭设置", exact: true }).click();
  await page.reload();
  await expect(page.locator(".app-shell")).toHaveAttribute("data-typography", "serif");
  expect(await optionalFamilies()).toEqual([]);
  await page.getByLabel("输入学习问题").fill("สวัสดี");
  await expect.poll(optionalFamilies).toEqual(["Noto Sans Thai Variable"]);
  expect(writes).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false);
  if (page.viewportSize()!.width > 1100) {
    expect((await page.locator(".session-sidebar").boundingBox())!.x).toBe(0);
  }
});
