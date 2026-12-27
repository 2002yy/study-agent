import PptxGenJS from "pptxgenjs";

import { storyboard } from "./storyboard";

// Rasterize only the bundled scenes for PowerPoint viewers without SVG support.
async function slideImage(index: number, ending: number) {
  const image = new Image();
  image.src = storyboard(index, ending);
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = 960;
  canvas.height = 1200;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas unavailable");
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/png");
}

export async function exportFilm(pages: string[][], ending: number) {
  const deck = new PptxGenJS();
  deck.layout = "LAYOUT_WIDE";
  deck.title = "星环回声";
  deck.author = "Study Agent";
  const fontFace = "Microsoft YaHei";
  for (const [i, [title, body, note]] of pages.entries()) {
    const slide = deck.addSlide();
    slide.background = { color: "0E2432" };
    slide.addImage({ data:await slideImage(i, ending), x:0, y:0, w:6, h:7.5, altText:title+"，原创分镜插画" });
    const text = { x:6.55, w:6.25, margin:0, fontFace, color:"FFF9EC" };
    slide.addText(i ? "分镜解读    "+i+" / 4" : "原创短片分镜", {...text, y:1, h:0.5, fontSize:17, color:"F3C384"});
    slide.addText(title, {...text, y:1.85, h:0.95, fontSize:i ? 32 : 46, bold:true, objectName:"Title"});
    slide.addText(body, {...text, y:3.1, h:1.95, fontSize:21, valign:"top"});
    slide.addText(note, {...text, y:5.45, h:1.45, fontSize:17, color:"BBD3DF", valign:"top"});
    slide.addNotes(i === 4 ? "请观众提出另一种结局，并指出能支持它的画面。" : "请先让观众指出画面中可以直接观察到的细节，再讨论动机。");
  }
  await deck.writeFile({fileName:"星环回声.pptx", compression:true});
}
