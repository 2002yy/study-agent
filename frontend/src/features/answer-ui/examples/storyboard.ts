// A deterministic illustration, shared by the live viewer and local PPT export.
const shots = {
  cover: ["translate(285 215) rotate(-23) scale(1.05)", "translate(174 450) rotate(31) scale(.84)"],
  synopsis: ["translate(325 173) rotate(-25) scale(.65)", "translate(95 444) rotate(40) scale(.51)"],
  wide: ["translate(115 250) rotate(-30) scale(.86)", "translate(337 418) rotate(-15) scale(.34)"],
  signal: ["translate(-130 100) rotate(24) scale(1.35)", "translate(154 333) rotate(24) scale(2.4)"],
  contact: ["translate(348 337) rotate(-28) scale(.74)", "translate(102 167) rotate(36) scale(.48)"],
  ending: ["translate(260 310) rotate(-37) scale(.9)", "translate(150 407) rotate(35) scale(.49)"],
};

export type Scene = keyof typeof shots;
export type FilmPage = [scene: Scene, title: string, body: string, note: string];

export function storyboard(scene: Scene, ending = 0) {
  let seed = 711;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const repeat = (n:number, f:(i:number)=>string) => Array.from({length:n},(_,i)=>f(i)).join("");
  const stars = repeat(460,()=>`<circle cx="${random()*480}" cy="${random()*600}" r="${.25+random()**5*1.5}" opacity="${.25+random()*.75}"/>`);
  const bands = repeat(110,i=>`<path d="M-210 ${i*3-165}q180 ${random()*30+10} 420 0" stroke="${i%3?"#ffe5a2":"#812f43"}" stroke-width="${random()*5}" opacity="${random()*.36}"/>`);
  const rings = repeat(85,i=>`<ellipse rx="${195+i*1.9}" ry="${35+i*.34}" stroke="${i%5?"#e9bc8c":"#fffad5"}" stroke-width="${random()*2}" opacity="${i>48&&i<55?0:.18+random()*.67}"/>`);
  const ship = `<g id="ship" stroke="#172637" stroke-width="2">
    <path d="M-106 0H108M-76 -62V62M78 -62V62" stroke="#94a7ba" stroke-width="5"/>
    ${[-1,1].map(d=>`<g transform="scale(${d} 1)">
    <rect x="35" y="-51" width="103" height="102" fill="url(#cells)" stroke="#a1b9b9"/>
    <path d="M34 0H138M85 -51V51" stroke="#d1a678" stroke-width="3"/>
    <path d="M12 -38H34V42H12Z" fill="#8699a7"/><path d="M16 -30H32V-15H16Z" fill="#da7734"/>
    <path d="M15 44V59H32V44Z" fill="#445562"/></g>`).join("")}
    <path d="M-21 50V-48L-10 -65H10L21 -48V50Z" fill="url(#steel)"/>
    <path d="M-20 -35H20M-20 22H20M-20 37H20M0 -65V-92" stroke="#664d44" stroke-width="4"/>
    <circle r="17" fill="#142639" stroke="#b99c73" stroke-width="4"/><circle r="9" fill="#7fe9fc"/>
    <path d="M-10 50L-18 69H18L10 50Z" fill="#354557"/>
    <circle cy="-92" r="4" fill="#ff8257" stroke="none"/></g>`;
  const [view, craft] = shots[scene];
  const echo = scene === "contact" || (scene === "ending" && ending === 1);
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="480" height="600" viewBox="0 0 480 600">
  <defs>
    <radialGradient id="space" cx=".8" cy=".2" r=".96"><stop stop-color="#295675"/><stop offset=".5" stop-color="#15233f"/><stop offset="1" stop-color="#050b19"/></radialGradient>
    <radialGradient id="world" cx=".3" cy=".1" r=".95"><stop stop-color="#fff1b7"/><stop offset=".45" stop-color="#d78054"/><stop offset="1" stop-color="#421c40"/></radialGradient>
    <radialGradient id="shade" cx=".14" cy=".14" r=".94"><stop offset=".38" stop-color="#090f28" stop-opacity="0"/><stop offset=".84" stop-color="#090f28" stop-opacity=".95"/><stop offset="1" stop-color="#433655"/></radialGradient>
    <linearGradient id="steel"><stop stop-color="#fff2d7"/><stop offset=".56" stop-color="#adbccc"/><stop offset="1" stop-color="#384159"/></linearGradient>
    <pattern id="cells" width="17" height="12" patternUnits="userSpaceOnUse"><rect width="17" height="12" fill="#244c78" stroke="#8badcc" stroke-width="1"/></pattern>
    <clipPath id="planet"><circle r="159"/></clipPath><clipPath id="front"><rect x="-400" width="800" height="90"/></clipPath>
    <g id="rings" fill="none">${rings}</g>${ship}
  </defs>
  <rect width="480" height="600" fill="url(#space)"/><g fill="#fff6dd">${stars}</g>
  <g transform="${view}"><use href="#rings"/><circle r="160" fill="url(#world)" stroke="#fce5ab" stroke-width="2"/>
  <g clip-path="url(#planet)" fill="none">${bands}</g><circle r="159" fill="url(#shade)"/>
  <g clip-path="url(#front)"><use href="#rings"/></g></g>
  <use href="#ship" transform="${craft}"/>
  ${scene === "synopsis" ? `<g font-family="Microsoft YaHei, sans-serif" font-size="29">
    <path d="M135 398 Q189 298 320 331 Q385 342 414 263" stroke="#81f1e4" stroke-width="3" fill="none" stroke-dasharray="8 8"/>
    <circle cx="420" cy="243" r="8" fill="#ffcb80"/><circle cx="420" cy="243" r="20" fill="none" stroke="#ffcb80" stroke-width="2"/>
    <text x="375" y="394" text-anchor="end" fill="#ffdb9a">望舒号失联点</text>
    <path d="M438 253V385H387" stroke="#ffcb80" fill="none" stroke-width="2"/>
    <text x="38" y="538" fill="#affff0">逐光号 · 搜救航线</text>
  </g>` : ""}
  ${echo?'<use href="#ship" transform="translate(354 157) rotate(36) scale(.32)"/>':""}
  ${scene === "signal" || scene === "ending" ? `<path d="M0 547H480" stroke="#6595ae" opacity=".4"/><path stroke="#80f2e0" stroke-width="2" fill="none" d="M0 547${repeat(240,i=>" L"+i*2+" "+(547+Math.sin(i*1.8)*Math.exp(-((i%80-40)**2)/60)*27))}"/>`:""}
  </svg>`);
}
