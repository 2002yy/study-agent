// All scenes use the same camera. Only locally authored SVG goes into the export.
export function storyboard(page: number) {
  const before = page === 1;
  const passing = page === 2;
  const seats = Array.from({length:6}, (_,i) =>
    '<rect x="68" y="'+(346+i*14)+'" width="313" height="10" rx="3"/>').join("");
  const rain = Array.from({length:170}, (_,i) =>
    '<path d="M'+(i*197%480)+' '+(i*139%600)+'l-5 15"/>').join("");
  const windows = Array.from({length:7}, (_,i) =>
    '<rect x="'+(i*86-36)+'" y="209" width="56" height="77" rx="4"/>').join("");
  const traveler = before ? '<path d="M113 431Q108 345 138 314Q163 292 188 328L203 430L191 447L181 523H154L149 449H118Z" fill="#142535"/><circle cx="153" cy="288" r="28" fill="#142535"/><path d="M134 312L184 320L178 336L131 323Z" fill="#f2b96b"/>' : "";
  const train = passing ? '<g><rect x="-20" y="176" width="530" height="205" fill="#54768b"/><g fill="#ffce84">'+windows+'</g><path d="M0 318H480" stroke="#c0604c" stroke-width="9"/></g>'
    : before ? "" : '<path d="M325 317V277Q359 255 393 277V317Z" fill="#254559"/><g fill="#ff6653"><circle cx="337" cy="301" r="4"/><circle cx="381" cy="301" r="4"/></g>';
  const pose = before ? "translate(224 426) rotate(-90) scale(.75)" : "translate(301 347)";
  const scene = `<svg xmlns="http://www.w3.org/2000/svg" width="480" height="600" viewBox="0 0 480 600">
  <defs>
    <linearGradient id="sky" x2="0" y2="1"><stop stop-color="#102235"/><stop offset="1" stop-color="#80a7ac"/></linearGradient>
    <linearGradient id="floor" x2=".3" y2="1"><stop stop-color="#557989"/><stop offset="1" stop-color="#102437"/></linearGradient>
    <radialGradient id="halo"><stop stop-color="#ffd68d" stop-opacity=".87"/><stop offset="1" stop-color="#ffab48" stop-opacity="0"/></radialGradient>
  </defs>
  <path fill="url(#sky)" d="M0 0H480V330H0Z"/>
  <path fill="url(#floor)" d="M0 306H480V600H0Z"/>
  <path d="M361 307L480 396M364 307L480 342M354 307L480 516" stroke="#9dc0c0" stroke-width="3" fill="none"/>
  ${train}
  <path d="M0 0H480L0 136ZM20 106H39V443H20Z" fill="#0c1c2c"/>
  <circle cx="114" cy="167" r="139" fill="url(#halo)"/>
  <path d="M114 40V140" stroke="#1a2835" stroke-width="5"/>
  <circle cx="114" cy="158" r="18" fill="#fff3c6"/>
  <path d="M68 153L96 126H132L161 153Z" fill="#1a2835"/>
  <path d="M113 401L180 600H16Z" fill="#ffc780" opacity=".17"/>
  <g stroke="#cee9ed" stroke-width="1" opacity=".22">${rain}</g>
  <ellipse cx="226" cy="525" rx="192" ry="12" fill="#0a1c2b" opacity=".7"/>
  <path d="M90 348V521M359 348V521M61 439H389" stroke="#102232" stroke-width="13"/>
  <g fill="#2d3137">${seats}</g>
  <path d="M65 428H385" stroke="#ad8662" stroke-width="4"/>
  ${traveler}
  <g transform="${pose}"><path d="M-14 4V-7A14 14 0 0 1 14 -7V179" stroke="#4c2e29" stroke-width="6" fill="none"/>
  <path d="M12 14L-10 54L14 168L37 54L17 14Z" fill="#db3d30"/>
  <path d="M13 14L5 53L14 168L-10 54Z" fill="#ff6947"/><path d="M14 168L20 53L16 14L37 54Z" fill="#a72726"/>
  <path d="M-6 67H34" stroke="#7d2926" stroke-width="7"/></g></svg>`;
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(scene);
}
