/**
 * Drawer: Ciara's "no file open" figure. A rounded file tray with one blank
 * divider standing at the back and five empty slots on its floor. The slot
 * under the pointer lights its floor dot, and the divider leans back to show
 * the bare floor. The slider is that lean, in degrees.
 */
const {
  Cam, clamp, facing, fillet, fit, hull, open, poly, proj, rad, ringAt, rrect, run, seg,
  tdone, tset, tval, tween, disposer, flatDot, mk, place, pointer, register, unproj,
} = HL;

const N = 6, W = 84, H = 46, G = 14, TW = 22, TH = 7, TK = 1.4, T0 = 10, REST = -12;
const X0 = -5, X1 = W + 5, Y0 = -9, Y1 = (N - 1) * G + 9, WH = 20, WR = 6, WT = 2.4;

const LR = (pts) => (pts[0][0] <= pts[pts.length - 1][0] ? pts : pts.slice().reverse());

/** The tray, which never moves: `far` is painted before the divider, `near` after it. */
function tray(P, front, outer, inner) {
  const far = [
    [poly(hull(ringAt(P, outer, 0).concat(ringAt(P, outer, WH)))), "sil"],
    [poly(ringAt(P, inner, WH)), "nf"],
    [open(ringAt(P, run(inner, (q) => !front(q)), 2.5)), "nf lo"],
  ];
  const iF = LR(ringAt(P, run(inner, front), WH)), oT = LR(ringAt(P, run(outer, front), WH)), oB = LR(ringAt(P, run(outer, front), 0));
  const hx = (X0 + X1) / 2, onFront = (ring) => ring.map((q) => P(q.u, Y1, q.v));
  const near = [
    [poly([...iF, oT[oT.length - 1], ...oB.slice().reverse(), oT[0]]), "fo"],
    [open(oT), "nf lo"],
    [open(iF), "nf"],
    [open([oT[0], ...oB, oT[oT.length - 1]]), "nf sil"],
    [poly(onFront(rrect(hx - 11, 6.5, hx + 11, 12.5, 3, 5))), "nf"],
  ];
  return { far, near };
}

const SHAPE = fillet(
  [[0, 0], [W, 0], [W, H], [T0 + TW, H], [T0 + TW, H + TH], [T0, H + TH], [T0, H], [0, H]],
  [1, 1, 3.2, 1.8, 2.4, 2.4, 1.8, 3.2],
);

/** The divider leaning th degrees: its back, its face and the one rule under its tab. */
function pose(P, th) {
  const s = Math.sin(rad(th)), c = Math.cos(rad(th));
  const w = (u, v) => P(u, v * s, v * c), wb = (u, v) => P(u, v * s - TK * c, v * c + TK * s);
  return { back: poly(SHAPE.map((p) => wb(p[0], p[1]))), face: poly(SHAPE.map((p) => w(p[0], p[1]))), head: seg(w(6, H - 9), w(W - 6, H - 9)) };
}

function mount({ stage, svg, read }, value) {
  const bag = disposer();
  let lean = value;

  const C = Cam(45, 0.5, 1.7);
  fit(C, [[X0, Y0, 0], [X1, Y1, -8], [X1, Y0, 0], [X0, Y1, 0], [X0, Y0, H + TH], [X1, -14, H + TH]], 200, 166);
  const P = proj(C), front = facing(C);
  const outer = rrect(X0, Y0, X1, Y1, WR, 6), inner = rrect(X0 + WT, Y0 + WT, X1 - WT, Y1 - WT, WR - WT, 6);
  const paths = tray(P, front, outer, inner);

  const g = mk("g", {}, svg);
  for (const [d, cls] of paths.far) mk("path", { d, class: cls }, g);
  // the empty slots: one dim dot on the floor where each file would stand
  const slots = [];
  for (let k = 1; k < N; k++) { const el = flatDot(g, C, 1.3, "dot off"); place(el, P(W / 2, k * G, 2.5)); slots.push(el); }
  const back = mk("path", { class: "lo" }, g), face = mk("path", { class: "sil hi" }, g), head = mk("path", { class: "nf lo" }, g);
  for (const [d, cls] of paths.near) mk("path", { d, class: cls }, g);

  const a = tween(REST);
  let drawn = NaN;
  const B = register(stage, (_dt, now) => {
    const th = tval(a, now);
    if (th !== drawn) {
      drawn = th;
      const q = pose(P, th);
      back.setAttribute("d", q.back); face.setAttribute("d", q.face); head.setAttribute("d", q.head);
    }
    return !tdone(a, now);
  });
  bag.add(B.unregister);

  // hit: the pointer on the tray's floor, which never moves
  let act = 0;
  function setActive(k) {
    if (k === act) return;
    act = k;
    tset(a, k ? lean : REST, performance.now(), 0);
    slots.forEach((el, i) => el.setAttribute("class", i + 1 === k ? "dot" : "dot off"));
    face.classList.toggle("hi", !k);
    read.textContent = k ? `slot ${k} · 0` : "rest";
    B.wake();
  }
  function hit(p) {
    const [x, y] = unproj(C, p[0], p[1], 2.5);
    if (x < X0 || x > X1 || y < G / 2 || y > Y1) return 0;
    return clamp(Math.round(y / G), 1, N - 1);
  }

  bag.add(pointer(stage, { move: (p) => setActive(hit(p)), leave: () => setActive(0) }));
  bag.add(() => svg.replaceChildren());
  return { set: (v) => { lean = v; if (act) { tset(a, lean, performance.now(), 0); B.wake(); } }, destroy: bag.dispose };
}

hairline({
  name: "drawer",
  means: "A file tray with a blank divider and five empty slots: the slot under the pointer lights, and holds nothing.",
  rules: [1, 5, 8, 10],
  range: [-16, -26, -36],
  tour: [[200, 200], [250, 230], null],
  mount,
});
