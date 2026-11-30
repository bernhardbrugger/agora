// CORE-BEGIN: ports of agora/debate.py (determine_phase, position_polarity, calculate_consensus)
const AGORA = (() => {
  "use strict";
  const STOP = new Set(["this","that","with","from","have","been","will","would","could","should","also","about","into",
    "than","them","then","their","there","these","those","what","when","where","which","while","more","some","such",
    "each","make","like","just","over","very","much","many","most","other","being","does","oder","aber","auch","noch",
    "schon","kann","eine","einen","einem","nicht","sich","sind","wird","dass","dies","diese","position","round","argue",
    "argument","think","believe","point","agree","disagree","must","need","want","said"]);
  const FOR = ["support","favor","favour","agree","endorse","beneficial","for","yes","should"];
  const AGAINST = ["oppose","against","reject","harmful","disagree","no","should not","bad"];
  const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  // Python's \b is Unicode-aware; these look-arounds reproduce it.
  const whole = w => new RegExp("(?<![\\p{L}\\p{N}_])" + esc(w) + "(?![\\p{L}\\p{N}_])", "u");

  function phase(r, n) {
    if (r === 1) return "opening";
    if (r === n) return "closing";
    if (n >= 4 && r === n - 1) return "cross_examination";
    return "rebuttal";
  }
  function positionLine(text) {
    const m = /POSITION:\s*(.+?)(?:\n|$)/i.exec(text);
    return m ? m[1] : null;
  }
  function polarity(text, detail) {
    const line = positionLine(text);
    if (line === null) return detail ? { pi: 0, f: [], a: [] } : 0;
    let pos = line.toLowerCase();
    const a = AGAINST.filter(w => whole(w).test(pos));
    pos = pos.replace(/(?<![\p{L}\p{N}_])should not(?![\p{L}\p{N}_])/gu, " ");
    const f = FOR.filter(w => whole(w).test(pos));
    const pi = Math.max(-1, Math.min(1, f.length - a.length));
    return detail ? { pi, f, a } : pi;
  }
  function keywords(text) {
    const words = text.toLowerCase().match(/(?<![\p{L}\p{N}_])[a-zäöüß]{4,}(?![\p{L}\p{N}_])/gu) || [];
    return new Set(words.filter(w => !STOP.has(w)));
  }
  function consensus(texts) {
    if (texts.length < 2) return { J: 1, P: null, C: 1 };
    const ks = texts.map(keywords), sims = [];
    for (let i = 0; i < ks.length; i++) for (let j = i + 1; j < ks.length; j++) {
      const a = ks[i], b = ks[j];
      if (!a.size && !b.size) sims.push(0.5);
      else if (!a.size || !b.size) sims.push(0);
      else { let inter = 0; a.forEach(w => { if (b.has(w)) inter++; }); sims.push(inter / (a.size + b.size - inter)); }
    }
    const J = sims.reduce((s, x) => s + x, 0) / sims.length;
    const pis = texts.map(t => polarity(t));
    if (pis.some(p => p !== 0)) {
      const avg = pis.reduce((s, x) => s + x, 0) / pis.length;
      const v = pis.reduce((s, x) => s + (x - avg) ** 2, 0) / pis.length;
      const P = Math.max(0, 1 - v);
      return { J, P, C: 0.6 * J + 0.4 * P };
    }
    return { J, P: null, C: J };
  }
  return { phase, polarity, positionLine, keywords, consensus };
})();
// CORE-END

const DEMO = {
  agents: ["The Analyst", "The Pragmatist", "The Devil's Advocate"],
  // turns[k] = the speakers' turns for round k + 1 when it is not the closing round
  turns: [
    ["Sunday opening gives students and shift workers quiet study space when every other public room is closed. POSITION: I support Sunday opening.",
     "Staff costs rise on weekends and the budget is fixed, so another service would shrink. POSITION: I oppose Sunday opening for now.",
     "Nobody has measured demand; volunteers could run a trial without new staff costs. POSITION: Neutral until a trial shows demand."],
    ["A volunteer trial answers the budget worry: open four Sundays, count visitors, keep staff costs flat. POSITION: I support a Sunday trial.",
     "A volunteer trial with flat staff costs removes my budget worry, if visitors are counted honestly. POSITION: I support a short Sunday trial.",
     "Counting visitors during a volunteer trial is fair, but four Sundays is too short to show demand. POSITION: I support a longer Sunday trial."],
    ["Run the volunteer Sunday trial for eight weeks, count visitors, keep staff costs flat, then decide. POSITION: I support an eight-week Sunday trial.",
     "Run the volunteer Sunday trial for eight weeks, count visitors and keep staff costs flat. POSITION: I support an eight-week Sunday trial.",
     "An eight-week volunteer Sunday trial that counts visitors and keeps staff costs flat is enough. POSITION: I support the eight-week Sunday trial."],
    ["Pragmatist, what visitor count would make you accept permanent Sunday opening? POSITION: I support Sunday opening.",
     "Analyst, who pays when volunteers leave after the trial and staff must cover Sundays? POSITION: I oppose permanent opening without new funding.",
     "Both of you assume demand is stable; what if exam season inflates the count? POSITION: Neutral on permanent opening."]
  ],
  closing: [
    "We agree on an eight-week volunteer trial that counts visitors and keeps staff costs flat. POSITION: I support the trial.",
    "We agree on an eight-week volunteer trial that counts visitors and keeps staff costs flat. POSITION: I support the trial, not permanent opening.",
    "We agree on an eight-week volunteer trial that counts visitors outside exam season. POSITION: I support the trial."
  ]
};

// Algorithm 1 on the demonstration turns; returns every played round.
function runDemo(dynamic, theta) {
  let n = 5, r = 0;
  const played = [];
  while (r < n) {
    r += 1;
    const ph = AGORA.phase(r, n);
    const texts = ph === "closing" ? DEMO.closing : DEMO.turns[r - 1];
    const s = AGORA.consensus(texts);
    const pis = texts.map(t => AGORA.polarity(t));
    let stop = false;
    if (dynamic && r >= 2 && s.C >= theta && r < n && ph !== "closing") { n = r + 1; stop = true; }
    played.push({ r, ph, texts, pis, J: s.J, P: s.P, C: s.C, stop, n });
  }
  return played;
}

const TEX = {
  "tex-1": String.raw`\varphi(r,N)=\begin{cases}\text{opening} & r=1,\\ \text{closing} & r=N,\; r>1,\\ \text{cross-examination} & N\ge 4,\; r=N-1,\\ \text{rebuttal} & \text{otherwise.}\end{cases}`,
  "tex-2": String.raw`\pi_i=\operatorname{clip}_{[-1,\,1]}\Bigl(\,\lvert F\cap W(s_i')\rvert-\lvert A\cap W(s_i)\rvert\,\Bigr).`,
  "tex-3": String.raw`J_r=\frac{2}{M(M-1)}\sum_{i<j}\frac{\lvert K_i\cap K_j\rvert}{\lvert K_i\cup K_j\rvert},`,
  "tex-4": String.raw`P_r=\max\Bigl(0,\;1-\frac{1}{M}\sum_{i=1}^{M}(\pi_i-\bar\pi)^2\Bigr).`,
  "tex-5": String.raw`C_r=\begin{cases}0.6\,J_r+0.4\,P_r & \text{if some }\pi_i\ne 0,\\ J_r & \text{otherwise.}\end{cases}`,
  "tex-6": String.raw`\begin{aligned}&\text{if } \textit{dynamic},\ r\ge 2,\ C_r\ge\theta,\ r<N \text{ and } \varphi(r,N)\ne\text{closing},\\ &\text{then } N\leftarrow r+1.\end{aligned}`,
  "tex-7": String.raw`\exists\,\sigma'\in\Sigma_i:\quad \frac{\lvert\sigma\cap\sigma'\rvert}{\lvert\sigma\cup\sigma'\rvert}\ge 0.8,`
};

const SVGNS = "http://www.w3.org/2000/svg";
const FONT = "Latin Modern Roman, serif";
function el(name, attrs, text) {
  const node = document.createElementNS(SVGNS, name);
  for (const k in attrs) node.setAttribute(k, attrs[k]);
  if (text !== undefined) node.textContent = text;
  return node;
}
function txt(x, y, s, extra) {
  return el("text", Object.assign({ x, y, "font-family": FONT, "font-size": 13, fill: "#000", "text-anchor": "middle" }, extra || {}), s);
}
function hatch(svg, id) {
  const defs = el("defs", {});
  const p = el("pattern", { id, width: 5, height: 5, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" });
  p.append(el("line", { x1: 0, y1: 0, x2: 0, y2: 5, stroke: "#000", "stroke-width": 1.3 }));
  defs.append(p);
  svg.append(defs);
}
const PHASE_LABEL = { opening: "opening", rebuttal: "rebuttal", cross_examination: "cross-ex.", closing: "closing" };
function phaseFill(ph, hatchId) {
  return { opening: "#000", rebuttal: "#fff", cross_examination: `url(#${hatchId})`, closing: "#9a9a9a" }[ph];
}
function mark(kind, x, y, s) {
  if (kind > 0) return el("circle", { cx: x, cy: y, r: s, fill: "#000" });
  if (kind < 0) return el("rect", { x: x - s * 0.95, y: y - s * 0.95, width: s * 1.9, height: s * 1.9, fill: "#000" });
  return el("circle", { cx: x, cy: y, r: s * 0.9, fill: "#fff", stroke: "#000", "stroke-width": 1.1 });
}

// Equations
for (const id in TEX) {
  const node = document.getElementById(id);
  if (node && window.katex) window.katex.render(TEX[id], node, { displayMode: true, throwOnError: false, output: "html" });
}

// Figure 1: phase map
(() => {
  const svg = document.getElementById("phase-svg"), slider = document.getElementById("phase-n"), out = document.getElementById("phase-n-out");
  if (!svg) return;
  function render() {
    const n = +slider.value;
    out.textContent = n;
    svg.textContent = "";
    hatch(svg, "hatch-phase");
    const L = 20, R = 640, gap = 4, w = (R - L - gap * (n - 1)) / n;
    for (let r = 1; r <= n; r++) {
      const ph = AGORA.phase(r, n), x = L + (r - 1) * (w + gap);
      svg.append(el("rect", { x, y: 8, width: w, height: 34, fill: phaseFill(ph, "hatch-phase"), stroke: "#000", "stroke-width": 0.9 }));
      svg.append(txt(x + w / 2, 62, String(r)));
      if (w >= 40) svg.append(txt(x + w / 2, 82, PHASE_LABEL[ph], { "font-size": w >= 60 ? 12.5 : 11, "font-style": "italic" }));
    }
  }
  slider.addEventListener("input", render);
  render();
})();

// Figure 2: polarity of a typed line
(() => {
  const input = document.getElementById("pos-in"), out = document.getElementById("pos-out");
  if (!input) return;
  const list = ws => ws.length ? ws.map(w => "“" + w + "”").join(", ") : "none";
  function render() {
    const d = AGORA.polarity("POSITION: " + input.value, true);
    const st = d.pi > 0 ? "for" : d.pi < 0 ? "against" : "neutral";
    out.innerHTML = "";
    const parts = [
      "For-words: " + list(d.f) + ". Against-words: " + list(d.a) + ". So ",
      ["i", "π"], " = " + (d.pi > 0 ? "+" : d.pi < 0 ? "−" : "") + Math.abs(d.pi) + ", and the stance is ", ["i", st], "."
    ];
    parts.forEach(p => {
      if (Array.isArray(p)) { const n = document.createElement(p[0]); n.textContent = p[1]; out.append(n); }
      else out.append(document.createTextNode(p));
    });
  }
  input.addEventListener("input", render);
  document.querySelectorAll("#pos-chips button").forEach(b => b.addEventListener("click", () => { input.value = b.textContent; render(); }));
  render();
})();

// Figure 3: the demonstration debate, revealed round by round
(() => {
  const svg = document.getElementById("chart");
  if (!svg) return;
  const $ = id => document.getElementById(id);
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const pauseBtn = $("pause"), dyn = $("dyn"), slider = $("theta"), thetaOut = $("theta-out");
  const protocol = $("protocol"), turnsBody = $("turns");
  const F = { l: 74, r: 632, t: 20, b: 262 };
  const STEP_MS = 1700, HOLD_MS = 4000;
  const xAt = r => F.l + (r - 0.5) * (F.r - F.l) / 5;
  const yAt = v => F.b - v * (F.b - F.t);
  let played, shown, wait, last = 0, userPaused = reduce, visible = true, raf = null;
  const running = () => !userPaused && visible;

  function init() { played = runDemo(dyn.checked, +slider.value); shown = 0; wait = 500; }

  function fmt(v) { return v.toFixed(2); }

  function draw() {
    const theta = +slider.value;
    thetaOut.textContent = fmt(theta);
    svg.textContent = "";
    // frame and ticks
    svg.append(el("rect", { x: F.l, y: F.t, width: F.r - F.l, height: F.b - F.t, fill: "none", stroke: "#000", "stroke-width": 0.9 }));
    for (let v = 0; v <= 1.0001; v += 0.25) {
      svg.append(el("line", { x1: F.l, y1: yAt(v), x2: F.l + 6, y2: yAt(v), stroke: "#000", "stroke-width": 0.8 }));
      svg.append(el("line", { x1: F.r - 6, y1: yAt(v), x2: F.r, y2: yAt(v), stroke: "#000", "stroke-width": 0.8 }));
      svg.append(txt(F.l - 10, yAt(v) + 4.5, fmt(v), { "text-anchor": "end" }));
    }
    svg.append(txt(24, (F.t + F.b) / 2 + 5, "C", { "font-style": "italic", "font-size": 15 }));
    // threshold
    svg.append(el("line", { x1: F.l, y1: yAt(theta), x2: F.r, y2: yAt(theta), stroke: dyn.checked ? "#000" : "#aaa", "stroke-width": 1, "stroke-dasharray": "5 4" }));
    svg.append(txt(F.r - 8, yAt(theta) - 7, "θ", { "text-anchor": "end", "font-style": "italic", "font-size": 14, fill: dyn.checked ? "#000" : "#999" }));
    // rounds
    const planned = shown ? played[shown - 1].n : 5;
    for (let r = 1; r <= 5; r++) {
      const p = played[r - 1], isShown = r <= shown, beyond = r > planned;
      const ph = isShown ? p.ph : AGORA.phase(r, planned);
      const col = beyond ? "#aaa" : isShown ? "#000" : "#777";
      svg.append(el("line", { x1: xAt(r), y1: F.b, x2: xAt(r), y2: F.b - 6, stroke: "#000", "stroke-width": 0.8 }));
      svg.append(txt(xAt(r), F.b + 20, String(r), { fill: col, "font-weight": isShown ? 700 : 400 }));
      svg.append(txt(xAt(r), F.b + 37, beyond ? "skipped" : PHASE_LABEL[ph], { fill: col, "font-style": "italic", "font-size": 12.5 }));
      if (isShown) p.pis.forEach((pi, i) => svg.append(mark(pi, xAt(r) + (i - 1) * 17, F.b + 62, 4.8)));
    }
    svg.append(txt((F.l + F.r) / 2, F.b + 92, "round, phase, stances of the three speakers", { "font-style": "italic", "font-size": 12.5 }));
    // consensus
    const pts = played.slice(0, shown);
    if (pts.length > 1) svg.append(el("polyline", { points: pts.map(p => xAt(p.r) + "," + yAt(p.C)).join(" "), fill: "none", stroke: "#000", "stroke-width": 1.15 }));
    pts.forEach(p => {
      if (p.stop) svg.append(el("circle", { cx: xAt(p.r), cy: yAt(p.C), r: 8.5, fill: "none", stroke: "#000", "stroke-width": 1 }));
      svg.append(el("circle", { cx: xAt(p.r), cy: yAt(p.C), r: 4.2, fill: "#000" }));
      const below = p.C > 0.9;
      svg.append(txt(xAt(p.r), yAt(p.C) + (below ? 22 : -14), fmt(p.C), { "font-size": 12.5 }));
      if (p.stop) svg.append(txt(xAt(p.r), yAt(p.C) + (below ? 40 : -31), "(6): N ← " + p.n, { "font-style": "italic", "font-size": 12.5 }));
    });
    // bars, protocol, table
    const cur = pts[pts.length - 1];
    const bar = (k, v) => { $("fill-" + k).style.width = v === null || v === undefined ? "0" : (v * 100) + "%"; $("num-" + k).textContent = v === null ? "n/a" : v === undefined ? "–" : fmt(v); };
    bar("j", cur ? cur.J : undefined); bar("p", cur ? cur.P : undefined); bar("c", cur ? cur.C : undefined);
    $("theta-tick").style.left = (theta * 100) + "%";
    // sentence() only joins fixed words and numbers computed here, so innerHTML carries no outside text.
    protocol.innerHTML = cur ? sentence(cur, theta) : "Three speakers, five planned rounds. The rounds appear one at a time.";
    turnsBody.textContent = "";
    if (cur) cur.texts.forEach((t, i) => {
      const tr = document.createElement("tr");
      const pi = cur.pis[i];
      [DEMO.agents[i], AGORA.positionLine(t), (pi > 0 ? "+" : pi < 0 ? "−" : "") + Math.abs(pi)].forEach(v => {
        const td = document.createElement("td"); td.textContent = v; tr.append(td);
      });
      turnsBody.append(tr);
    });
  }

  function sentence(p, theta) {
    const head = "Round " + p.r + ", " + PHASE_LABEL[p.ph].replace("cross-ex.", "cross-examination") + ". ";
    const I = v => "<i>" + v + "</i>", nb = "\u00a0";
    const calc = p.P === null ? "No speaker states a polar position, so " + I("C") + nb + "=" + nb + I("J") + nb + "=" + nb + fmt(p.C) + ". "
      : I("C") + nb + "=" + nb + "0.6·" + fmt(p.J) + nb + "+" + nb + "0.4·" + fmt(p.P) + nb + "=" + nb + fmt(p.C) + ". ";
    const th = I("θ") + nb + "=" + nb + fmt(theta);
    let rule;
    if (p.ph === "closing") rule = "This is the closing round; the moderator now writes the synthesis.";
    else if (!dyn.checked) rule = "Without <code>--dynamic</code>, rule (6) is not checked.";
    else if (p.r === 1) rule = "Rule (6) does not fire after the opening.";
    else if (p.stop) rule = I("C") + nb + "≥" + nb + th + ", so rule (6) sets " + I("N") + nb + "=" + nb + p.n + " and the next round closes.";
    else rule = I("C") + nb + "&lt;" + nb + th + ", so the debate continues.";
    return head + calc + rule;
  }

  function advance(dt) {
    wait -= dt;
    if (wait > 0) return;
    if (shown < played.length) { shown += 1; wait = shown === played.length ? HOLD_MS : STEP_MS; }
    else { shown = 0; wait = 700; }
    draw();
  }
  function loop(ts) {
    raf = null;
    if (!running()) { last = 0; return; }
    const dt = last ? Math.min(ts - last, 100) : 0; last = ts;
    advance(dt);
    raf = requestAnimationFrame(loop);
  }
  function kick() { if (running() && !raf) raf = requestAnimationFrame(loop); }
  function restart() { init(); if (userPaused) shown = played.length; draw(); }

  pauseBtn.addEventListener("click", () => { userPaused = !userPaused; pauseBtn.textContent = userPaused ? "Play" : "Pause"; kick(); });
  $("reset").addEventListener("click", restart);
  dyn.addEventListener("change", restart);
  slider.addEventListener("input", restart);
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; kick(); }).observe(svg);

  init();
  if (reduce) { shown = played.length; pauseBtn.textContent = "Play"; }
  draw();
  kick();
})();

// Copy button
(() => {
  const b = document.getElementById("copy");
  if (!b) return;
  b.addEventListener("click", async () => {
    const text = document.getElementById("command").textContent.trim();
    try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; } catch (e) { b.textContent = "Select and copy manually"; }
    setTimeout(() => (b.textContent = "Copy the commands"), 1600);
  });
})();
