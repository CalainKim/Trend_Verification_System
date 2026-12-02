const W = 1920, H = 1080, F = 1700, SW = 1500, SH = 1050, GAP = 120, STEP = SH + GAP, D2R = Math.PI / 180;
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const lerp = (a, b, u) => a + (b - a) * u;
const ss = u => { u = clamp(u); return u * u * (3 - 2 * u); };
const eo = u => { u = clamp(u); return 1 - Math.pow(1 - u, 3); };
const eio = u => { u = clamp(u); return u < .5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2; };
const back = u => { u = clamp(u); const c = 1.9; return 1 + (c + 1) * Math.pow(u - 1, 3) + c * Math.pow(u - 1, 2); };   // 살짝 넘쳤다 돌아온다
const span = (t, a, b) => clamp((t - a) / (b - a));
const plateau = (t, a, b, r = .9) => ss(span(t, a, a + r)) * (1 - ss(span(t, b - r, b)));
const $ = id => document.getElementById(id);
const world = $('world');
const el = (html, cls) => { const d = document.createElement('div'); if (cls) d.className = cls; d.innerHTML = html; world.appendChild(d); return d; };
const IC = {
  play: '<svg viewBox="0 0 24 24"><rect x="2" y="5" width="20" height="14" rx="4" fill="#fff"/><path d="M10 9l5 3-5 3z" fill="#933895"/></svg>',
  pen: '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13 7l4 4"/></svg>',
  talk: '<svg viewBox="0 0 24 24" fill="#fff"><path d="M4 5h11a3 3 0 013 3v5a3 3 0 01-3 3H9l-4 3v-3a3 3 0 01-1-2V8a3 3 0 010-3z"/><circle cx="8" cy="10.5" r="1.2" fill="#933895"/><circle cx="11.5" cy="10.5" r="1.2" fill="#933895"/><circle cx="15" cy="10.5" r="1.2" fill="#933895"/></svg>',
  bag: '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linejoin="round"><path d="M5 8h14l-1 12H6z"/><path d="M9 8V6a3 3 0 016 0v2" stroke-linecap="round"/></svg>',
  cur: '<svg viewBox="0 0 40 48"><path d="M4 3l30 22-13 2.5 8 15-6 3-8-15-11 9z" fill="#fff" stroke="#1d1320" stroke-width="3" stroke-linejoin="round"/></svg>',
};

/* ---------- 카메라 ---------- */
// 설명하는 동안은 천천히 머물고, 다음 화면으로는 약 1초 만에 빠르게 내려간다
const KEYS = [[7.2, 150], [9.6, 380], [13.2, 560], [14.25, 1480], [18.6, 1660], [19.75, 2580], [30.6, 2940], [31.55, 3640], [41.2, 3860], [42.1, 4720], [51.5, 5020]];
const MOVES = [[13.2, 14.25, 1], [18.6, 19.75, -1], [30.6, 31.55, 1], [41.2, 42.1, -1]];   // 이동 구간: 살짝 뒤로 빠지며 옆으로 흔들린다
const KT = KEYS.map(k => k[0]), KY = KEYS.map(k => k[1]);
const KM = (() => {
  const n = KT.length, d = [], m = [];
  for (let i = 0; i < n - 1; i++) d.push((KY[i + 1] - KY[i]) / (KT[i + 1] - KT[i]));
  m[0] = d[0]; m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
  for (let i = 0; i < n - 1; i++) { const a = m[i] / d[i], b = m[i + 1] / d[i], s = a * a + b * b; if (s > 9) { const k = 3 / Math.sqrt(s); m[i] = k * a * d[i]; m[i + 1] = k * b * d[i]; } }
  m[0] *= .25; return m;
})();
function flyY(t) {
  if (t <= KT[0]) return KY[0] - (KT[0] - t) * KM[0];
  if (t >= KT[KT.length - 1]) return KY[KY.length - 1] + (t - KT[KT.length - 1]) * KM[KM.length - 1] * .3;
  let i = 0; while (KT[i + 1] < t) i++;
  const h = KT[i + 1] - KT[i], u = (t - KT[i]) / h, u2 = u * u, u3 = u2 * u;
  return (2 * u3 - 3 * u2 + 1) * KY[i] + (u3 - 2 * u2 + u) * h * KM[i] + (-2 * u3 + 3 * u2) * KY[i + 1] + (u3 - u2) * h * KM[i + 1];
}
const tAt = y => { let lo = 7.2, hi = 52; for (let k = 0; k < 40; k++) { const m = (lo + hi) / 2; flyY(m) < y ? lo = m : hi = m; } return lo; };

// 줌인: 중요한 장면에서 그쪽으로 다가간다 [시작, 끝, 다가가는 비율, 볼 곳 x, y, 기울기 줄임]
const ZOOM = [
  [9.9, 13.0, .30, 660, 414, 8],                 // 가장 빨리 는 신호 카드
  [14.0, 18.0, .30, 900, STEP + 523, 8],          // 근거 원문 줄
  [22.2, 30.4, .22, 750, 2 * STEP + 600, 6],      // 옷 사진과 태그
  [31.6, 34.4, .26, 912, 3 * STEP + 258, 8],      // 검증 기록 카드
  [41.9, 44.8, .26, 560, 4 * STEP + 248, 8],      // 이번 주 할 일 카드
];
const RS = 51.5, TILT = 44, OVER_D = 10200, CARD_S = .6, CARD_D = F / CARD_S, CARD_TOP = 336;
const flyD = t => lerp(3800, 1850, eo(span(t, 7.2, 10.6)));
const flyTh = t => lerp(26, TILT, eio(span(t, 7.2, 10.6)));
function flight(t) {
  let cx = SW / 2, cy = flyY(t), D = flyD(t), th = flyTh(t);
  for (const [a, b, dir] of MOVES) {
    const u = span(t, a - .15, b + .15); if (u <= 0 || u >= 1) continue;
    const w = Math.sin(Math.PI * u);
    D *= 1 + .16 * w; cx += dir * 160 * Math.sin(Math.PI * u) * (1 - u); th += 5 * w;
  }
  for (const [a, b, k, tx, ty, dth] of ZOOM) {
    const z = plateau(t, a, b, 1.0);
    if (!z) continue;
    cx = lerp(cx, tx, z * .85); cy = lerp(cy, ty, z * .75); D *= 1 - k * z; th -= dth * z;
  }
  return { cx, cy, D, th };
}
function camera(t) {
  let dof = ss(span(t, 7.6, 9.5)), c;
  const mid = 2.5 * STEP - GAP / 2;
  if (t < RS) c = flight(t);
  else if (t < RS + 1.5) {
    const f = flight(RS), e = ss(span(t, RS, RS + 1.5));
    c = { cx: SW / 2, D: Math.exp(lerp(Math.log(f.D), Math.log(OVER_D), e)), th: lerp(f.th, 0, ss(span(t, RS + .35, RS + 1.25))),
      cy: lerp(f.cy, mid, ss(span(t, RS + .15, RS + 1.4))) };
    dof *= 1 - ss(span(t, RS + .05, RS + 1.05));
  } else if (t < RS + 1.72) { c = { cx: SW / 2, D: OVER_D * (1 - .035 * ss(span(t, RS + 1.5, RS + 1.72))), th: 0, cy: mid }; dof = 0; }
  else {
    const u = eio(span(t, RS + 1.72, RS + 2.22)), Ds = OVER_D * .965;
    let D = Math.exp(lerp(Math.log(Ds), Math.log(CARD_D), u));
    if (t > RS + 2.22) D = CARD_D * (1 - .02 * ss(span(t, RS + 2.22, 60)));
    const s = F / D, top0 = H / 2 - mid * (F / Ds);
    c = { cx: SW / 2, D, th: 0, cy: (H / 2 - lerp(top0, CARD_TOP, u)) / s }; dof = 0;
  }
  c.dof = dof; return c;
}
// 원근 투영을 거꾸로 푼다: 높이 Z 에서 화면 (sx, sy) 에 보이는 바닥 좌표와 그 자리의 원근 배율
function unproject(c, sx, sy, Z) {
  const s = Math.sin(c.th * D2R), co = Math.cos(c.th * D2R), A = (sy - H / 2) / F;
  const Yr = (A * (c.D - Z * co) + Z * s) / (co + A * s);
  const k = F / (c.D - Yr * s - Z * co);
  return { X: c.cx + (sx - W / 2) / k, Y: c.cy + Yr, k };
}

/* ---------- 바닥 ---------- */
const NAMES = [['01', '초기 신호'], ['02', '근거 원문'], ['03', '유형과 상품'], ['04', '검증 기록'], ['05', '이번 주 할 일']];
const floor = [];
for (let i = 0; i < 5; i++) {
  floor.push({ e: el(`<img src="assets/s${i}.jpg">`, 'scr'), x: 0, y: i * STEP, w: SW, h: SH, scr: i });
  floor.push({ e: el(`<small>${NAMES[i][0]}</small>${NAMES[i][1]}`, 'lab'), x: -1480, y: i * STEP + 330, w: 1100, h: 280, lab: 1 });
}

/* ---------- 조각 ---------- */
const P = [], BY = {};
function piece(e, o) { const sh = el('', 'sh'); const p = Object.assign({ e, sh, x: 0, y: 0, w: 100, h: 100, z: 60, a: 30, t0: 0, dur: 1.2, ph: P.length * .7 }, o); P.push(p); if (o.id) BY[o.id] = p; return p; }
// 화면에 고정해 보이는 카드: 화면 좌표(sx, sy)와 화면 크기 배율(px)로 둔다
function screenCard(e, o) { return piece(e, Object.assign({ scr: 1 }, o)); }
const MT = 25.0;
const TILES = [['play', -330, 140, 190, -1], ['pen', -250, 470, 150, -1], ['talk', 1640, 120, 180, 1], ['bag', 1560, 460, 150, 1]];

function build(meta) {
  // [높이, 일어서는 각도, 일어서기 시작] 카메라가 그 장면에 도착한 뒤 차례로 일어선다
  const LIFT = { hero: [90, 34, 9.7], rate: [60, 26, 10.0], lead: [56, 28, 10.25], q0: [60, 28, 14.3], q1: [95, 34, 14.5], q2: [105, 36, 14.7], q3: [88, 32, 14.9],
    st1: [85, 34, 31.9], st2: [115, 38, 32.1], st3: [85, 34, 32.3] };
  for (const m of meta.pieces) {
    const k = m.name[0] === 'a' ? +m.name[2] : 0;
    const L = LIFT[m.name] || [70 + 20 * (k % 2), 34, 42.1 + k * .12];
    const y = m.screen * STEP + m.y;
    const slot = el('', 'slot'); slot.style.width = m.w + 'px'; slot.style.height = m.h + 'px';
    piece(el(`<img src="assets/${m.name}.png">`, 'pc'), { id: m.name, x: m.x, y, w: m.w, h: m.h, z: L[0], a: L[1], t0: L[2], dur: .95, stand: 1, slot, ph: k + m.y * .01 });
  }
  TILES.forEach(([ic, x, y, z, dir], k) => {
    piece(el(IC[ic], 'tile'), { x, y, w: 200, h: 200, z, a: 40, t0: 7.3 + k * .2, dur: 1.5, fly: dir, k });
    piece(el('', 'ring'), { x, y, w: 200, h: 200, z, a: 40, t0: 99, ring: k });
  });
  const S3 = 2 * STEP, PY = S3 + 420;
  piece(el('<span>“<b>스트라이프</b> 셔츠를 …”</span><small>셔츠 영상</small>', 'chip quote'), { x: 420, y: S3 + 110, w: 400, h: 108, z: 70, a: 30, t0: 21.0, dur: .9, stand: 1, ph: 1 });
  piece(el('<span>“<b>줄무늬</b>가 올블랙에 …”</span><small>슬랙스 영상</small>', 'chip quote'), { x: 900, y: S3 + 150, w: 420, h: 108, z: 80, a: 30, t0: 21.35, dur: .9, stand: 1, ph: 2 });
  [['tee', 'Stripe'], ['shirt', '스트라이프'], ['pants', '스트라이프']].forEach(([src, nm], k) => {
    const x = 330 + k * 330, h = [130, 110, 120][k], t0 = 22.3 + k * .28;
    piece(el(`<img src="assets/${src}.jpg">`, 'photo'), { x, y: PY + [0, -30, 10][k], w: 270, h: 338, z: h, a: 46, t0, dur: 1.0, stand: 1, ph: 3 + k });
    piece(el(`<small>상품명</small>${nm}`, 'chip'), { x: x + 135 - (nm.length > 6 ? 130 : 110), y: PY + 380, w: nm.length > 6 ? 260 : 220, h: 64, z: h + 30, a: 54, t0: t0 + .4, dur: .9, stand: 1, name: k });
  });
  screenCard(el('#줄무늬 <i>pattern.stripe</i>', 'tag'), { w: 430, h: 80, z: 380, sx: 960, sy: 470, px: 1.15, on: MT + .9, off: MT + 5.2, pop: 1 });
  screenCard(el('글자 일치 <b>0/3</b> → 사전 연결 <b>3/3</b>', 'count'), { w: 470, h: 58, z: 360, sx: 960, sy: 572, px: 1.1, on: MT + 1.35, off: MT + 5.2 });
  screenCard(el('<b data-n="77.9" data-d="1">0<small>%</small></b><span>급등 상품 지속 판정 정확도</span><em>모두 소멸로 판정할 때 66.3%</em>', 'num'), { w: 520, h: 250, z: 260, sx: 680, sy: 530, px: 1, on: 34.6, off: 40.8, cnt: [34.8, 36.4] });
  screenCard(el('<b data-n="42" data-d="0">0<small>일</small></b><span>검색 신호가 판매보다 먼저 (중간값)</span><em>판매 반응 30건 중 미리 잡은 3건 기준</em>', 'num'), { w: 520, h: 250, z: 260, sx: 1240, sy: 530, px: 1, on: 35.3, off: 40.8, cnt: [35.5, 37.1] });
  screenCard(el('<span class="h">POST</span> /hooks/trend-signal\n{ <span class="k">"label"</span>: <span class="s">"줄무늬"</span>,\n  <span class="k">"tags"</span>: [<span class="s">"pattern.stripe"</span>, <span class="s">"item.shirt"</span>],\n  <span class="k">"change_7d"</span>: <span class="s">"+180%"</span> }', 'code'),
    { w: 700, h: 250, z: 260, sx: 760, sy: 540, px: 1, on: 45.0, off: 48.3, hook: 1 });
  screenCard(el(IC.bag, 'tile solid'), { w: 200, h: 200, z: 260, sx: 1350, sy: 520, px: .95, on: 45.6, off: 51.2 });
  screenCard(el('<small style="font-family:GM;font-size:22px;opacity:.75">쇼핑몰</small>전송 완료 ✓', 'ok'), { w: 270, h: 62, z: 260, sx: 1350, sy: 680, px: 1.05, on: 48.1, off: 51.2, pop: 1 });
  // 사용자 흐름: 커서가 차례로 누른다 [대상 조각, 누르는 때, 대상 안 위치(가운데 기준)]
  window.CLICKS = [['hero', 11.2, -60, -30], ['q1', 15.9, -230, 0], ['st2', 33.4, 40, 10], ['ac0', 43.7, 20, 10]];
  window.CUR = el(IC.cur, 'cur'); window.RIP = el('', 'rip');
  seek(0);
}

/* ---------- 위쪽 제목 자막 ---------- */
const CAPS = [
  [8.7, 18.8, '01', '바깥에서 먼저 뜨는 신호를 잡습니다'],
  [19.9, 30.6, '02', '이름이 달라도 같은 특징이면 하나로 묶습니다'],
  [31.6, 41.3, '03', '일주일 뒤에도 버티는지 스스로 채점합니다'],
  [42.3, 50.9, '04', '이번 주 할 일을 정리해 쇼핑몰로 바로 보냅니다'],
];
/* ---------- 아래 설명 자막 ---------- */
const SUBS = [
  [0.4, 2.5, '옷 유행은 보통 판매 순위가 오른 뒤에야 알게 됩니다'],
  [2.7, 6.6, '하지만 사람들은 그보다 먼저 유튜브와 블로그에서 그 옷을 이야기합니다'],
  [7.5, 10.3, '그래서 유튜브, 블로그, 커뮤니티 글을 매일 모읍니다'],
  [10.5, 13.6, '이번 주 가장 빨리 늘어난 옷의 특징을 한눈에 보여 주고'],
  [13.9, 18.6, '어떤 글에서 나온 신호인지 원문까지 바로 확인할 수 있습니다'],
  [19.9, 24.7, '그런데 같은 줄무늬도 영상과 쇼핑몰이 서로 다른 이름으로 부릅니다'],
  [24.9, 30.4, '의류 사전이 이름을 하나로 묶어, 글자로는 0개였던 상품을 모두 찾아냅니다'],
  [31.6, 35.0, '신호가 맞았는지는 일주일 뒤 실제 순위로 스스로 채점합니다'],
  [35.2, 41.0, '급등 상품의 지속 여부를 77.9% 맞혔고, 검색 신호는 판매보다 42일 먼저였습니다'],
  [42.2, 46.7, '마지막으로 이번 주에 할 일을 상품별로 정리하고'],
  [46.9, 51.0, '쇼핑몰 서버로 바로 보내, 관련 상품을 곧바로 배치할 수 있습니다'],
  [51.6, 54.0, '포착, 묶기, 확인, 검증, 행동까지 한 곳에서'],
];
const wrapWords = txt => txt.split(' ').map(w => `<span class="wd" style="margin:0 .12em 0 0">${w}</span>`).join('');
let capIdx = -2, subIdx = -2;
function captions(t) {
  const i = CAPS.findIndex(c => t >= c[0] - .05 && t < c[1] + .6);
  if (i !== capIdx) { capIdx = i; if (i >= 0) { $('capn').textContent = CAPS[i][2]; $('capt').innerHTML = wrapWords(CAPS[i][3]); } }
  $('cap').style.display = i >= 0 ? 'block' : 'none';
  if (i >= 0) {
    const [t0, t1] = CAPS[i], out = ss(span(t, t1, t1 + .5));
    $('capn').style.opacity = ss(span(t, t0, t0 + .3)) * (1 - out);
    [...$('capt').children].forEach((w, k) => {
      const u = eo(span(t, t0 + .12 + k * .07, t0 + .5 + k * .07));
      w.style.opacity = u * (1 - out); w.style.transform = `translateY(${18 * (1 - u) - 14 * out}px)`; w.style.filter = `blur(${12 * (1 - u) + 10 * out}px)`;
    });
  }
  const j = SUBS.findIndex(c => t >= c[0] && t < c[1]);
  if (j !== subIdx) { subIdx = j; if (j >= 0) $('subt').textContent = SUBS[j][2]; }
  const sb = $('sub');
  if (j < 0) { sb.style.opacity = 0; return; }
  const [a, b] = SUBS[j], u = ss(span(t, a, a + .25)) * (1 - ss(span(t, b - .2, b)));
  sb.style.opacity = u; sb.style.transform = `translateX(-50%) translateY(${10 * (1 - ss(span(t, a, a + .3)))}px)`;
}

/* ---------- 문제 제기 (0~7.5초) ---------- */
$('h1').innerHTML = wrapWords('판매 순위가 오르면');
$('h2').innerHTML = ['이미', '<span class="y">늦습니다</span>'].map(w => `<span class="wd">${w}</span>`).join('');
$('hfoot').innerHTML = wrapWords('유행은 판매보다 먼저, 말로 시작됩니다');
const sig = (x, c, k) => 440 - 360 / (1 + Math.exp(-(x - c) / k));
const curve = (c, k) => { let d = ''; for (let x = 0; x <= 1300; x += 10) d += (x ? 'L' : 'M') + x + ' ' + sig(x, c, k).toFixed(1); return d; };
$('pA').setAttribute('d', curve(470, 70)); $('pB').setAttribute('d', curve(960, 70));
$('dA').setAttribute('cy', sig(380, 470, 70)); $('dB').setAttribute('cy', sig(880, 960, 70));
function hook(t) {
  const on = t < 8.2; $('hook').style.display = on ? 'block' : 'none'; if (!on) return;
  const out = ss(span(t, 6.7, 7.7));
  $('hook').style.opacity = 1 - out; $('hook').style.filter = `blur(${16 * out}px)`; $('hook').style.transform = `scale(${1 + .06 * out})`;
  const words = (id, s0, step) => [...$(id).children].forEach((w, k) => {
    const u = eo(span(t, s0 + k * step, s0 + k * step + .4));
    w.style.opacity = u; w.style.transform = `translateY(${22 * (1 - u)}px)`; w.style.filter = `blur(${14 * (1 - u)}px)`;
  });
  words('h1', .3, .09); words('h2', .85, .14);
  const up = eio(span(t, 2.0, 2.8));
  $('hk').style.transform = `translateY(${-140 * up}px) scale(${lerp(1, .55, up)})`;
  $('chart').style.opacity = ss(span(t, 2.3, 2.7));
  $('rA').setAttribute('width', 1300 * eio(span(t, 2.5, 4.4)));
  $('rB').setAttribute('width', 1300 * eio(span(t, 3.5, 5.4)));
  $('mA').style.opacity = ss(span(t, 3.4, 3.8)); $('mB').style.opacity = ss(span(t, 4.7, 5.1));
  const a = eo(span(t, 5.1, 5.9)); $('arL').setAttribute('x2', lerp(400, 858, a)); $('mC').style.opacity = ss(span(t, 5.1, 5.3));
  $('lg').style.opacity = ss(span(t, 2.6, 3.0));
  words('hfoot', 5.7, .06);
}

/* ---------- 끝 화면 ---------- */
$('l1').innerHTML = '판매보다 먼저,'.split(' ').map(w => `<span class="wd">${w}</span>`).join('');
$('l2').innerHTML = '바깥에서 뜨는 옷을 찾습니다'.split(' ').map(w => `<span class="wd">${w}</span>`).join('');
$('ft3').innerHTML = IC.play;

function place(e, x, y, z, rx, op, extra = '') { e.style.transform = `translate3d(${x}px,${y}px,${z}px) rotateX(${rx}deg)${extra}`; e.style.opacity = op; e.style.visibility = op > .003 ? 'visible' : 'hidden'; }
// 떠 있는 조각 면 위의 한 점(조각 가운데 기준 lx, ly)의 3D 좌표
function onPiece(p, lx, ly) { const r = p.cur; return { x: r.cx + lx, y: r.cy + ly * Math.cos(r.aa * D2R), z: r.zz - ly * Math.sin(r.aa * D2R), aa: r.aa }; }

function seek(t) {
  const c = camera(t);
  world.style.transform = `translateZ(${F - c.D}px) rotateX(${c.th}deg) translate(${-c.cx}px,${-c.cy}px)`;
  $('view').style.opacity = ss(span(t, 6.9, 8.0));
  const dive = span(t, RS + 1.72, RS + 2.1);
  for (const f of floor) {
    f.e.style.width = f.w + 'px'; f.e.style.height = f.h + 'px';
    let op = 1;
    if (f.scr > 0 || f.lab) op = 1 - dive;
    if (f.lab) op *= ss(span(t, RS + .15, RS + 1.05));
    if (f.scr === 0) f.e.style.borderRadius = lerp(24, 56, span(t, RS + 1.72, RS + 2.22)) + 'px';
    place(f.e, f.x, f.y, 0, 0, op);
  }
  const hl = {};                                         // 커서가 누른 조각의 노란 테두리
  for (const [id, tc] of window.CLICKS || []) hl[id] = plateau(t, tc + .05, tc + 1.9, .25);
  for (const p of P) {
    let x = p.x, y = p.y, z = p.z, a = p.a, op = 1, sc = 1, u = eo(span(t, p.t0, p.t0 + p.dur)), extra = '';
    if (p.stand) {
      const f = span(t, p.t0, p.t0 + p.dur), g = span(t, p.t0 + .1, p.t0 + p.dur + .15), done = ss(span(t, p.t0 + p.dur, p.t0 + p.dur + .5));
      z = p.z * back(f) + 7 * Math.sin(t * 1.7 + p.ph) * done;
      a = p.a * back(g) + 1.6 * Math.sin(t * 1.3 + p.ph) * done; u = 1;
      if (p.slot) place(p.slot, p.x, p.y, 1, 0, ss(f * 3) * (t > RS + 1.72 ? 1 - span(t, RS + 1.72, RS + 2.1) : 1));
    }
    if (p.fly) {                                         // 수집 타일: 화면 밖에서 돌며 날아와 튕기듯 앉는다
      const f = span(t, p.t0, p.t0 + p.dur), b = back(f), e = eo(f);
      x = lerp(p.x + p.fly * 2600, p.x, b); y = lerp(p.y - 1500, p.y, e); z = lerp(1300, p.z, e);
      a = lerp(0, p.a, e); sc = lerp(.45, 1, b); u = 1; op = ss(f * 4);
      extra = ` rotateZ(${(1 - b) * p.fly * 260}deg)`;
    }
    if (p.ring !== undefined) {                          // 앉는 순간 신호 고리가 번진다
      const tl = 7.3 + p.ring * .2 + 1.3, r = span(t, tl, tl + 1.1);
      u = 1; sc = lerp(1, 1.9, eo(r)); op = (1 - r) * (r > 0 ? .9 : 0);
    }
    if (p.name !== undefined) {
      const m = eio(span(t, MT + p.name * .07, MT + .95 + p.name * .07));
      const tgt = unproject(c, 960, 470, 380);
      x = lerp(x, tgt.X - p.w / 2, m); y = lerp(y, tgt.Y - p.h / 2, m);
      z = lerp(z * u, 380, m); a = lerp(a * u, c.th, m); u = 1;
      op = 1 - ss(span(t, MT + .9, MT + 1.1)); sc = lerp(1, .8, m);
    }
    if (p.scr) {                                         // 화면 좌표에 고정: 원근 투영을 거꾸로 풀어 둔다
      let sx = p.sx, sy = p.sy, px = p.px;
      const on = ss(span(t, p.on, p.on + .35)), off = 1 - ss(span(t, p.off, p.off + .4));
      op = on * off; px *= p.pop ? lerp(.6, 1, eo(span(t, p.on, p.on + .45))) : lerp(.85, 1, eo(span(t, p.on, p.on + .5)));
      if (p.hook) { const f = eio(span(t, 47.2, 48.2)); sx = lerp(sx, 1350, f); sy = lerp(sy, 520, f); px *= lerp(1, .12, f); op *= 1 - ss(span(t, 48.0, 48.25)); }
      const q = unproject(c, sx, sy, p.z);
      x = q.X - p.w / 2; y = q.Y - p.h / 2; z = p.z; u = 1; sc = px / q.k;
      a = c.th * back(span(t, p.on, p.on + .75)) + 1.5 * Math.sin(t * 1.5 + p.sx * .01) * ss(span(t, p.on + .75, p.on + 1.2));
      if (p.cnt) { const b = p.e.querySelector('b'), n = +b.dataset.n, d = +b.dataset.d, k = eo(span(t, p.cnt[0], p.cnt[1])); b.firstChild.nodeValue = (n * k).toFixed(d); }
      if (t > RS) op *= 1 - ss(span(t, RS, RS + .4));
    }
    const zz = z * u, aa = a * u;
    if (t > RS + 1.72) op *= 1 - dive;
    p.e.style.width = p.w + 'px'; p.e.style.height = p.h + 'px';
    if (p.id && hl[p.id] !== undefined) { const h = hl[p.id]; p.e.style.boxShadow = h > .001 ? `0 0 0 ${7 * h}px #ffd43b, 0 0 ${50 * h}px rgba(255,212,59,${.55 * h})` : 'none'; }
    place(p.e, x, y, zz, -aa, op, ` scale(${sc})${extra}`);
    p.cur = { cx: x + p.w / 2, cy: y + p.h / 2, zz, aa };
    const sh = p.sh; sh.style.width = p.w * sc + 'px'; sh.style.height = p.h * sc * Math.cos(aa * D2R) + 'px';
    sh.style.filter = `blur(${7 + .5 * zz}px)`;
    place(sh, x + p.w * (1 - sc) / 2 + .10 * zz, y + p.h * (1 - sc) / 2 + 4 + .36 * zz, 0, 0, (p.ring !== undefined ? 0 : .26) * op * (p.scr ? .5 : 1) * clamp(u * 3));
  }
  cursor(t);
  const b = c.dof;
  $('dofT').style.backdropFilter = `blur(${2 * b}px)`;
  $('fogT').style.opacity = .45 * b;
  $('dofB1').style.display = $('dofB2').style.display = 'none'; $('dofT').style.display = b > .01 ? 'block' : 'none';
  $('endbg').style.opacity = ss(span(t, RS + 2.05, RS + 2.55));
  hook(t); captions(t); overPhotos(t); endCard(t);
}

// 커서: 오른쪽 아래에서 미끄러져 와서 누르고(작아졌다 커짐), 물결이 퍼진 뒤 사라진다
function cursor(t) {
  const cu = window.CUR, rp = window.RIP; if (!cu) return;
  const k = (window.CLICKS || []).findIndex(([, tc]) => t > tc - 1.3 && t < tc + 1.6);
  if (k < 0) { cu.style.visibility = rp.style.visibility = 'hidden'; return; }
  const [id, tc, lx, ly] = window.CLICKS[k], p = BY[id];
  const m = eio(span(t, tc - 1.25, tc - .05));
  const pt = onPiece(p, lx + (1 - m) * 380, ly + (1 - m) * 260);
  const press = 1 - .18 * Math.sin(Math.PI * span(t, tc, tc + .22));
  const op = ss(span(t, tc - 1.3, tc - 1.0)) * (1 - ss(span(t, tc + 1.2, tc + 1.6)));
  cu.style.width = '64px'; cu.style.height = '77px'; cu.style.transformOrigin = '6% 6%';
  place(cu, pt.x - 4, pt.y - 4, pt.z, -pt.aa, op, ` translateZ(26px) scale(${press})`);
  const r = span(t, tc, tc + .7), q = onPiece(p, lx, ly);
  rp.style.width = rp.style.height = '120px';
  place(rp, q.x - 60, q.y - 60, q.z, -q.aa, (1 - r) * (r > 0 ? .95 : 0), ` translateZ(14px) scale(${lerp(.2, 1.4, eo(r))})`);
}

function overPhotos(t) {
  [[1330, 300, 250, -7], [1600, 520, 230, 6], [1360, 780, 240, -3]].forEach(([x, y, w, r], k) => {
    const e = $('op' + k), u = eo(span(t, RS + .7 + k * .1, RS + 1.3 + k * .1)), out = eio(span(t, RS + 1.75, RS + 2.2)), op = u * (1 - out);
    e.style.display = op > .005 ? 'block' : 'none'; if (op <= .005) return;
    const dx = out * (x - 960) * .9, dy = out * (y - 540) * .9 + (1 - u) * 60 + Math.sin(t * 1.4 + k) * 5;
    Object.assign(e.style, { width: w + 'px', height: w * 1.25 + 'px', left: x - w / 2 + dx + 'px', top: y - w * .625 + dy + 'px', opacity: op,
      transform: `rotate(${r + out * r}deg) scale(${lerp(.6, 1, u) * (1 + out * .5)})`, filter: `blur(${10 * (1 - u) + 14 * out}px)` });
  });
}

function endCard(t) {
  const T0 = RS + 2.15, on = t > T0; $('end').style.display = on ? 'block' : 'none'; if (!on) return;
  $('badge').style.opacity = ss(span(t, T0 + .12, T0 + .4));
  const wd = (id, s0, step) => [...$(id).children].forEach((w, i) => {
    const u = eo(span(t, s0 + i * step, s0 + i * step + .34));
    w.style.opacity = u; w.style.transform = `translateY(${16 * (1 - u)}px)`; w.style.filter = `blur(${12 * (1 - u)}px)`;
  });
  wd('l1', T0 + .22, .06); wd('l2', T0 + .46, .05);
  const cs = F / (CARD_D * (1 - .02 * ss(span(t, RS + 2.22, 60)))), cw = SW * cs, cl = W / 2 - cw / 2, cr = W / 2 + cw / 2, ct = CARD_TOP;
  const drift = Math.sin(t * 1.3) * 4, pop = k => eo(span(t, T0 + k * .07, T0 + .45 + k * .07));
  const ft = (id, x, y, s, rot, k) => {
    const e = $(id), u = pop(k);
    Object.assign(e.style, { width: s + 'px', height: s * (id === 'ft3' ? 1 : 1.2) + 'px', left: x - s / 2 + 'px', top: y - s / 2 + drift * (k % 2 ? -1 : 1) + 'px',
      transform: `rotate(${rot}deg) scale(${lerp(.4, 1, u)})`, opacity: u, filter: `blur(${8 * (1 - u)}px)` });
  };
  ft('ft1', cl + 10, ct + 30, 170, -9, 0); ft('ft2', cr - 6, ct + 46, 160, 8, 1); ft('ft3', cr + 70, ct + 420, 150, -6, 2);
  $('ft3').style.borderRadius = '40px';
  const blob = (id, x, y, r, col, k) => {
    const e = $(id), u = ss(span(t, T0, T0 + .85));
    Object.assign(e.style, { width: r + 'px', height: r + 'px', left: x - r / 2 + Math.sin(t * .7 + k) * 20 + 'px', top: y - r / 2 + 'px', background: col, filter: 'blur(80px)', opacity: .28 * u });
  };
  blob('bl1', 160, 1060, 480, '#f0b6ec', 0); blob('bl2', 1780, 1080, 520, '#ffffff', 1);
}

window.seek = seek;
window.READY = (async () => {
  build(window.PIECES);
  await document.fonts.ready;
  await Promise.all([...document.images].map(i => i.decode().catch(() => 0)));
  seek(0); return 1;
})();
