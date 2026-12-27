// These are small working extracts of the lessons' interaction patterns, not
// alternative renderers. Model output still goes through the normal protocol.
const steps = `<div class="sa-pair"><pre id="line"></pre><div class="sa-panel"><div class="sa-equation"><output id="value"></output><span id="calc"></span></div><div class="sa-trace" id="bars" aria-label="各步的 x 值"></div></div></div>
<div class="sa-actions"><span class="sa-count" id="count"></span><button id="back">上一步</button><button class="sa-primary" id="next">下一步</button></div>
<script>
const rows=[["x = 2",2],["x += 3",5],["x *= 2",10]],get=id=>document.getElementById(id);
let i=0;
function draw(){
 const [code,x]=rows[i];
 get("line").replaceChildren(...rows.map(([line],j)=>{
   const row=document.createElement(j===i?"mark":"span");
   row.textContent=line;
   return row;
 }));
 get("bars").replaceChildren(...rows.map(([,v],j)=>{
   const bar=document.createElement("span");
   bar.style.height=(j<=i?v*10:0)+"%";
   if(j<=i)bar.appendChild(document.createElement("span")).textContent=v;
   if(j===i)bar.setAttribute("aria-current","step");
   return bar;
 }));
 get("count").textContent="第 "+(i+1)+" / "+rows.length+" 步";
 get("value").textContent="x = "+x;
 get("calc").textContent=i?rows[i-1][1]+(i===1?" + 3":" × 2"):"初始值";
 get("back").disabled=i===0;
 get("next").textContent=i===rows.length-1?"再走一遍":"下一步";
 const change=i?"从 "+rows[i-1][1]+" 变成 "+x:"被赋值为 "+x;
 window.studyUI.setState({观察:"第 "+(i+1)+" 步执行 "+code+" 后，x "+change});
}
get("next").addEventListener("click",()=>{i=(i+1)%rows.length;draw()});
get("back").addEventListener("click",()=>{i=Math.max(0,i-1);draw()});
draw();
</script>`;

const motion = `<div class="sa-panel sa-axis"><svg viewBox="0 0 200 78" role="img" aria-label="弹簧振子，中线为平衡位置">
<defs>
<radialGradient id="jade" cx=".29" cy=".22" r=".8"><stop stop-color="#a5f2d8"/><stop offset=".42" stop-color="#31aa89"/><stop offset=".85" stop-color="#116b60"/><stop offset="1" stop-color="#18534f"/></radialGradient>
<linearGradient id="steel" x2="0" y2="1"><stop stop-color="#384e73"/><stop offset=".35" stop-color="#7198be"/><stop offset=".7" stop-color="#3a638f"/><stop offset="1" stop-color="#203f65"/></linearGradient>
</defs>
<path d="M6 16V52M1 23L6 18M1 31L6 26M1 39L6 34M1 47L6 42M1 55L6 50" stroke="#72898a"/>
<path d="M20 65H180M20 62V68M180 62V68M100 61V69" stroke="#78948f" stroke-width=".7"/>
<path d="M30 65H180" stroke="#93aaa6" stroke-width="2.5" stroke-dasharray=".5 9.5"/>
<path d="M100 6V62M20 34H180" stroke="#75958d" stroke-width=".65" stroke-dasharray="2 2"/>
<path id="coil" fill="none" stroke="url(#steel)" stroke-linecap="round"/>
<path id="distance" stroke="#218364" stroke-width="2" stroke-linecap="round"/>
<g id="marker"><path d="M0 45V65" stroke="#218364" stroke-width=".7" stroke-dasharray="1 2"/>
<ellipse cy="47" rx="8" ry="1.3" fill="#164e47" opacity=".14"/>
<circle cy="65" r="2.3" fill="#187961" stroke="white" stroke-width=".8"/></g>
<path id="direction" d="M-9 0H9M5 -3L9 0L5 3" stroke="#ab6219" stroke-width="1.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
<circle id="dot" cy="34" r="9" fill="url(#jade)"/>
</svg><div><span>−8</span><span>0</span><span>+8</span></div></div>
<div class="sa-measure"><label>相位 φ <input id="phase" name="相位" type="range" min="0" max="360" value="60"></label>
<output class="sa-note" id="readout"></output><button id="compare"></button></div>
<script>
const get=id=>document.getElementById(id);
function draw(){
 const angle=+get("phase").value,x=angle%180===90?0:8*Math.cos(angle*Math.PI/180);
 const cx=100+10*x;
 get("dot").setAttribute("cx",cx);
 get("distance").setAttribute("d","M100 65H"+cx);
 get("marker").setAttribute("transform","translate("+cx+" 0)");
 const side=angle%180===0?0:angle<180?-1:1;
 get("direction").setAttribute("transform","translate("+cx+" 12) scale("+side+" 1)");
 get("compare").textContent=angle===60?"换到 300°":"换到 60°";
 const pitch=(cx-14)/7;
 get("coil").setAttribute("stroke-width",Math.min(1.65,pitch*.55));
 get("coil").setAttribute("d","M6 34"+("c-4 -11 1 -11 3 0c2 11 "+(pitch+1)+" 11 "+(pitch-3)+" 0").repeat(7));
 const info="位移 "+x.toFixed(1)+" cm，"+(side===0?"瞬时静止":side<0?"向左":"向右");
 get("readout").textContent=angle+"° · "+info;
 window.studyUI.setState({观察:"相位 "+angle+"° 时，"+info});
}
const slider=get("phase");
slider.addEventListener("input",draw);
get("compare").addEventListener("click",()=>{slider.value=slider.value==="60"?300:60;slider.dispatchEvent(new Event("input",{bubbles:true}))});
draw();
</script>`;

const styleGuide = "交互 HTML 可直接用宿主样式类。sa-pair 双列窄屏自动堆叠，sa-panel 绘图区，sa-actions 操作行，sa-primary 主按钮，sa-note 读数说明。优先保留足够绘图空间，计量单位写在数值旁。";
const format = /^(?:请)?(?:只用文字|只要文字|仅用文字|纯文字(?:回答|解释|说明)|text only\b)/i;

// Only unambiguous turns opt out of the full catalogue. A mention in a quote
// or a request with mixed media must not disable the interactive capability.
export function conciseTurn(question: string) {
  const text = question.trim();
  if (/^(?:嗨|早安|晚安|你好|谢谢你?|hi|hello|thanks)[呀啊啦哦～!！。.…\s]*$/i.test(text)) {
    return "简短自然地接话，尊重用户的表达习惯。";
  }
  const mixed = /[\n`]|(?:再|另外|然后|同时|还要|并且|也要|最后|和|以及|配上|加上|附上|并|[+＋、]|\band\b).{0,18}(?:图|表|动画|演示|交互|模拟|音频|视频|html|svg|chart|image)/i;
  if (format.test(text) && !mixed.test(text)) {
    return "本轮用户明确要求文字。用文字回应，保留必要的来源和单位，沿用已有上下文。";
  }
  return "";
}

export function visualHint(question: string) {
  const text = question.trim();
  if (!text || /只(?:用|要)文字|纯文字|仅用文字|(?:不要|不用|无需|不需要).{0,6}(?:图|交互|演示|动画|界面)|只.{0,4}(?:源码|代码)/.test(text)) return "";
  if (/逐行(?:解释|分析|讲解)/.test(text) && !/交互|演示|动画|单步|模拟器/.test(text)) return "";
  if (/静态图|示意图|流程图|结构图|关系图|静态\s*svg/i.test(text)
      && !/可交互|能拖动|要动画/.test(text)) {
    return "静态图参考。用 svg 围栏，先安排节点，再从边缘连线。箭头用折线，标签避开线段。手机上看不清的说明移至正文，保留图名和核心关系。";
  }
  if (/象棋/.test(text) && /对弈|复盘|模拟|点击|推演|走子/.test(text)) {
    return styleGuide + "棋局用同一份盘面计算轮次、合法落点和棋谱，支持点选、回退与改走。说明采用的棋种及规则边界，只支持预设变化时明确标为演示。";
  }
  if (/攻略/.test(text) && /分支|跳转|路线|交互/.test(text)) {
    return styleGuide + "分支攻略按玩家目标列出条件、成本和后果。允许跳转到已到达的节点并恢复当时的资源。区分游戏事实与假设，缺失数值不编造。";
  }
  if (/影视|电影|短片|影评/.test(text) && /ppt|幻灯片|翻页/i.test(text)) {
    return styleGuide + "有剧情依据时，先用无剧透的剧情简介交代主角、目标和悬念，再分析镜头。用内联 SVG 绘制分镜示意，配合 HTML 翻页解读，不依赖外部图片或生图服务，提供目录跳转、页码和当前页追问。分清画面证据和个人解读，未看过素材时说明依据，不虚构时间码。仅有网页时不得声称已生成可下载文件。";
  }
  if (!/交互|演示|逐行|逐步执行|单步|模拟器|动画|拖动|滑块|可调|可操作|interactive|step[ -]through|animate/i.test(text)) return "";
  const code = /逐行|逐步执行|单步|算法|排序|二分查找|递归|代码|引用传递|传参|指针|堆栈|内存|\bjava\b|python/i.test(text);
  const physics = /振动|振子|简谐|弹簧|抛体|摆动|波形|振幅|相位|加速度|运动轨迹|pendulum|oscillat/i.test(text)
    || (!code && /物理|位移|受力|速度方向/.test(text));
  if (!code && !physics) return /交互|模拟器|可操作|滑块|拖动|interactive/i.test(text) ? styleGuide : "";
  const example = physics ? motion : steps;
  const principle = physics
    ? "用自然的口吻点出值得比较的两个位置。让滑块、图形和读数共享一个物理量。时间演化时加播放和暂停，暂停后允许拖动。"
    : "在正文指出哪一次赋值最容易想错。执行、回退和重置都用同一步骤更新高亮、变量和结果。对象图按创建时机显示，引用线跟随节点位置。";
  return [styleGuide, principle, "如需交互，借鉴下面的局部实现。按实际问题重写内容、参数与计算，不能照搬示例数据。仍按 interactive JSON 格式交付。", example].join("\n");
}
