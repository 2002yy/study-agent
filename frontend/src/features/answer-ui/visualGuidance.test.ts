import { expect, it } from "vitest";
import { packAnswerUiContext } from "./answerUiProtocol";
import { INTERACTIVE_CONTEXT } from "./interactiveRuntime";

function unpack(question: string, lesson="课程记录") {
  const raw = packAnswerUiContext(" 保留我的要求 ", lesson, question);
  const result = JSON.parse(raw.slice("__STUDY_AGENT_TURN_CONTEXT_V1__".length));
  expect(result.conversation_instruction).toBe(" 保留我的要求 ");
  expect(result.turn_context).toContain(lesson);
  expect(result.turn_context).toContain("【自由交互界面 v1】");
  return result.turn_context as string;
}

it.each(["你好！", "晚安", "只用文字解释前面那张图", "请仅用文字回答为什么速度最大"])(
  "keeps a small transient payload for %s", question=>{
    const context = unpack(question);
    expect(context.length).toBeLessThan(100);
    expect(context).not.toContain("study-ui");
  }
);

it.each(["明天会下雨吗", "你好，给我做一个仪表盘", "只用文字说明第一步，然后演示动画", "只要文字和图片", "请仅用文字概括并附上视频", "讲讲‘只用文字’这个选项", "继续修改"])(
  "keeps the capability catalogue for %s", question=>{
    expect(unpack(question)).toContain(INTERACTIVE_CONTEXT);
  }
);

it("keeps examples separate across turns and sends no embedded user input",()=>{
  const code = unpack("逐行演示这个算法 123456789");
  const motion = unpack("想拖动弹簧，看速度方向");
  const svg = unpack("请画出算法流程图");
  expect(code).toContain("sa-pair");
  expect(code).toContain("沿用当前角色的口吻");
  expect(code).toContain("别重述标题");
  expect(motion).toContain("值得比较的两个位置");
  expect(unpack("用 Python 逐行演示排序速度")).toContain("rows[i]");
  expect(unpack("逐行解释代码，做成交互演示")).toContain("rows[i]");
  expect(unpack("逐行解释代码")).not.toContain("rows[i]");
  expect(unpack("看看这部动画电影")).not.toContain("sa-panel");
  expect(unpack("逐行解释代码，不需要界面")).not.toContain("rows[i]");
  expect(code).toContain("rows[i]");
  expect(code).not.toContain("123456789");
  expect(code).not.toContain("id=\"coil\"");
  expect(motion).toContain("id=\"coil\"");
  expect(motion).not.toContain("rows[i]");
  expect(svg).toContain("静态图参考");
  expect(svg).not.toContain("sa-pair");
  for(const question of ["只要源码，模拟弹簧运动", "不要交互，讲解 Java 传参", "Java 为什么按值传递？", "继续"]) {
    expect(unpack(question)).not.toContain("sa-pair");
  }
});

it("omits the optional example first when lesson context consumes the budget",()=>{
  const room=12000-unpack("", "x").length;
  const lesson = "a".repeat(room-10)+"结束";
  const context = unpack("逐行演示算法",lesson);
  expect(context).not.toContain("rows[i]");
  expect(context.endsWith("结束")).toBe(true);
  expect(context.length).toBeLessThanOrEqual(12000);
});

it("guides multi-step lessons without promising file creation by the model", () => {
  expect(unpack("模拟一盘象棋")).toContain("合法落点");
  expect(unpack("游戏分支攻略")).toContain("恢复当时的资源");
  expect(unpack("电影解读 PPT")).toContain("无剧透的剧情简介");
  expect(unpack("电影解读 PPT")).toContain("内联 SVG 绘制分镜");
  expect(unpack("电影解读 PPT")).toContain("不得声称已生成可下载文件");
  expect(unpack("纯文字解释象棋走子")).not.toContain("合法落点");
});
