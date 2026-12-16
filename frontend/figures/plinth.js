/**
 * Plinth: Ciara's "no result yet" figure. A chart's base with its back wall
 * and five bar footprints, and no bars. The footprint under the pointer takes
 * the bright stroke and a dashed guide rises from it to where its bar would
 * stop. The slider is that guide's height.
 */
const {
  Cam, clamp, facing, fit, open, poly, prism, proj, ringAt, rings, rrect, seg, spring, stepS,
  disposer, mk, pointer, put, register, solid, unproj,
} = HL;

const EX = 128, EY = 64, PB = 6, K = 5, FW = 14, STEP = 23, FY0 = 22, FY1 = 36, WALL = 52, GRID = [16, 32, 48];
const fx = (k) => 10 + k * STEP;

function mount({ stage, svg, read }, value) {
  const bag = disposer();
  let top = value;

  const C = Cam(45, 0.5, 1.7);
  fit(C, [[-4, -4, -PB], [EX + 4, EY + 4, -PB], [EX + 4, -4, -PB], [-4, EY + 4, -PB], [0, 0, WALL], [EX, 0, WALL]], 200, 166);
  const P = proj(C), front = facing(C);
  const g = mk("g", {}, svg);

  // back to front: the wall at the far edge, its grid, the base, then the footprints on it
  const [wr, wi] = rings(-4, -4, EX + 4, 0, 1.6, 0.8);
  put(solid(g), prism(P, front, wr, wi, -PB, WALL));
  mk("path", { d: GRID.map((z) => seg(P(2, 0, z), P(EX - 2, 0, z))).join(""), class: "nf lo" }, g);
  const [br, bi] = rings(-4, 0, EX + 4, EY + 4, 8, 2.2);
  put(solid(g), prism(P, front, br, bi, -PB, 0));

  const feet = [], guides = [];
  for (let k = 0; k < K; k++) {
    guides.push(mk("path", { class: "nf dash" }, g));
    feet.push(mk("path", { d: poly(ringAt(P, rrect(fx(k), FY0, fx(k) + FW, FY1, 2.4, 4), 0)), class: k === 2 ? "nf hi" : "nf lo" }, g));
  }
  const sp = feet.map(() => spring(0, { eps: 0.05 })), drawn = feet.map(() => NaN);

  const B = register(stage, (dt) => {
    let m = false;
    sp.forEach((s, k) => {
      if (stepS(s, dt)) m = true;
      const h = Math.max(0, s.x);
      if (h === drawn[k]) return;
      drawn[k] = h;
      const cx = fx(k) + FW / 2, cy = (FY0 + FY1) / 2;
      guides[k].setAttribute("d", h < 0.5 ? "" : open([P(cx, cy, 0), P(cx, cy, h)]) + open(ringAt(P, rrect(fx(k), FY0, fx(k) + FW, FY1, 2.4, 4), h)));
    });
    return m;
  });
  bag.add(B.unregister);

  // hit: the pointer on the base's top, which never moves
  let act = -1;
  function setActive(k) {
    if (k === act) return;
    act = k;
    sp.forEach((s, i) => { s.t = i === k ? top : 0; });
    feet.forEach((el, i) => el.setAttribute("class", i === (k < 0 ? 2 : k) ? "nf hi" : "nf lo"));
    read.textContent = k < 0 ? "rest" : `bar ${k + 1} · 0`;
    B.wake();
  }
  function hit(p) {
    const [x, y] = unproj(C, p[0], p[1], 0);
    if (x < 0 || x > EX || y < 4 || y > EY) return -1;
    return clamp(Math.round((x - 10 - FW / 2) / STEP), 0, K - 1);
  }

  bag.add(pointer(stage, { move: (p) => setActive(hit(p)), leave: () => setActive(-1) }));
  bag.add(() => svg.replaceChildren());
  return { set: (v) => { top = v; if (act >= 0) { sp[act].t = top; B.wake(); } }, destroy: bag.dispose };
}

hairline({
  name: "plinth",
  means: "A chart's base with five bar footprints and no bars: under the pointer, a dashed guide shows where one would stand.",
  rules: [1, 5, 6, 10],
  range: [18, 32, 46],
  tour: [[150, 170], [230, 200], null],
  mount,
});
