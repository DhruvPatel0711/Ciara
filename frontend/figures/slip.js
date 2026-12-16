/**
 * Slip: Ciara's "could not read" figure. A stack of three sheets, the middle
 * one slid out of line. The sheet under the pointer takes the bright stroke;
 * the slipped one, pointed at, slides part of the way back. The slider is how
 * far back it slides, as a share of the slip.
 */
const {
  Cam, facing, fit, prism, proj, rings, spring, stepS, unproj,
  disposer, mk, pointer, put, register, solid,
} = HL;

const SW = 72, SD = 50, TH = 4, GAP = 2, DX = -22, DY = -8, BAD = 1;
const z0 = (i) => i * (TH + GAP);

function mount({ stage, svg, read }, value) {
  const bag = disposer();
  let share = value;

  const C = Cam(45, 0.5, 2.8);
  fit(C, [[DX, DY, 0], [SW, SD, 0], [SW, DY, z0(2) + TH], [DX, SD, 0], [0, 0, z0(2) + TH]], 200, 166);
  const P = proj(C), front = facing(C);
  const g = mk("g", {}, svg);

  // bottom to top, so a sheet covers the one under it
  const sheets = [0, 1, 2].map((i) => ({ i, el: solid(g), sp: spring(i === BAD ? 1 : 0, { eps: 0.002 }), drawn: NaN }));
  function draw(s) {
    const t = s.sp.x;
    if (t === s.drawn) return;
    s.drawn = t;
    const [r, n] = rings(DX * t, DY * t, SW + DX * t, SD + DY * t, 5, 1.6);
    put(s.el, prism(P, front, r, n, z0(s.i), z0(s.i) + TH));
  }
  sheets[BAD].el.sil.classList.add("hi");

  const B = register(stage, (dt) => {
    let m = false;
    for (const s of sheets) { if (stepS(s.sp, dt)) m = true; draw(s); }
    return m;
  });
  bag.add(B.unregister);

  /** Rule 01, stepped parts: each sheet's rest top, the highest one under the pointer. */
  function hit(p) {
    for (let i = 2; i >= 0; i--) {
      const o = i === BAD ? 1 : 0, [x, y] = unproj(C, p[0], p[1], z0(i) + TH);
      if (x >= DX * o && x <= SW + DX * o && y >= DY * o && y <= SD + DY * o) return i;
    }
    return -1;
  }
  let act = -2;
  function setActive(k) {
    if (k === act) return;
    act = k;
    sheets[BAD].sp.t = k === BAD ? 1 - share : 1;
    sheets.forEach((s) => s.el.sil.classList.toggle("hi", s.i === (k < 0 ? BAD : k)));
    read.textContent = k < 0 ? "rest" : `sheet ${k + 1} · ${k === BAD ? "off" : "ok"}`;
    B.wake();
  }

  bag.add(pointer(stage, { move: (p) => setActive(hit(p)), leave: () => setActive(-1) }));
  bag.add(() => svg.replaceChildren());
  return { set: (v) => { share = v; if (act === BAD) { sheets[BAD].sp.t = 1 - share; B.wake(); } }, destroy: bag.dispose };
}

hairline({
  name: "slip",
  means: "A stack of three sheets with the middle one out of line: pointed at, it slides part of the way back.",
  rules: [1, 4, 5, 8],
  range: [0.2, 0.45, 0.7],
  tour: [[150, 140], [230, 190], null],
  mount,
});
