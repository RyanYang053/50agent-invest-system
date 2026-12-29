"use strict";
/* Everything interactive in a report. No libraries, no network. Data comes from the JSON block in the page. */
const data = JSON.parse(document.getElementById("data").textContent);
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
};
const usd = (v) => (v < 0 ? "-$" : "$") + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (v, digits = 1) => (v * 100).toFixed(digits) + "%";

/* The same ten-year cash flow model as atlas_pro/research.py. tests/test_desk_web.py checks they agree. */
const fade = (start, end, years) => Array.from({ length: years }, (_, i) => start + ((end - start) * i) / (years - 1));
function valuePerShare(model, plan) {
  const { years, tax, da_rate: wear, nwc_rate: working } = model;
  const growth = plan.flat === undefined ? fade(plan.growth, plan.terminal, years) : Array(years).fill(plan.flat);
  const margin = fade(model.first_year_margin, plan.margin, years);
  const settled = Math.min(Math.max(wear + plan.terminal * model.plant, 0), 0.8);
  const capex = [...fade(model.capex_first, settled, model.capex_years), ...Array(years - model.capex_years).fill(settled)];
  const step = (before, rate, i) => {
    const sales = before * (1 + rate);
    const profit = sales * margin[i];
    return [sales, profit - Math.max(profit, 0) * tax + sales * wear - sales * capex[i] - (sales - before) * working];
  };
  let sales = model.revenue, total = 0, cash;
  for (let i = 0; i < years; i++) {
    [sales, cash] = step(sales, growth[i], i);
    total += cash / (1 + plan.wacc) ** (i + 1);
  }
  const last = step(sales, plan.terminal, years - 1)[1];
  if (last <= 0 || plan.wacc - plan.terminal < 0.005) return null;
  total += last / (plan.wacc - plan.terminal) / (1 + plan.wacc) ** years;
  return total > 0 ? Math.max(0, (total - model.net_debt) / model.diluted_shares) : null;
}
function impliedGrowth(model, plan, price) {
  const at = (flat) => valuePerShare(model, { ...plan, flat });
  let low = -0.3, high = 1;
  const start = at(low), end = at(high);
  if (start === null || end === null || end < start || start > price || end < price) return null;
  for (let i = 0; i < 60; i++) {
    const middle = (low + high) / 2;
    if (at(middle) > price) high = middle; else low = middle;
  }
  return (low + high) / 2;
}
window.atlas = { data, valuePerShare, impliedGrowth };

/* theme */
$("theme").addEventListener("click", () => {
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
});

/* fact pop-over: any number or citation opens its source */
let pop = null, popOwner = null;
const closePop = () => { pop?.remove(); popOwner?.removeAttribute("aria-expanded"); pop = popOwner = null; };
function openFact(owner) {
  const id = owner.dataset.fact, fact = data.facts[id];
  const same = popOwner === owner;
  closePop();
  if (!fact || same) return;
  pop = el("div", { className: "pop" }, el("b", { className: "big", textContent: fact.text }), el("div", { textContent: `${fact.label}, ${fact.period === "latest" ? "latest" : fact.period}${fact.end ? ` (to ${fact.end})` : ""}` }));
  pop.setAttribute("role", "status");
  if (fact.formula) pop.append(el("div", { className: "soft", textContent: `= ${fact.formula}` }));
  if (fact.note) pop.append(el("div", { className: "soft", textContent: fact.note }));
  if (fact.url) pop.append(el("div", { style: "margin-top:8px" }, el("code", { textContent: fact.tag }), el("br"), el("a", { href: fact.url, target: "_blank", rel: "noopener", textContent: `${fact.form} filed ${fact.filed}` })));
  if (fact.inputs?.length) pop.append(el("div", { style: "margin-top:8px" }, "From ", ...fact.inputs.filter((i) => data.facts[i]).slice(0, 6).map((i) => cite(i))));
  document.body.append(pop);
  const box = owner.getBoundingClientRect(), width = pop.offsetWidth;
  pop.style.left = `${Math.max(16, Math.min(box.left + scrollX, scrollX + document.documentElement.clientWidth - width - 16))}px`;
  pop.style.top = `${box.bottom + scrollY + 8}px`;
  owner.setAttribute("aria-expanded", "true");
  popOwner = owner;
}
const cite = (id) => { const b = el("button", { className: "fact cite", type: "button", textContent: id }); b.dataset.fact = id; return b; };
document.addEventListener("click", (event) => {
  const owner = event.target.closest("[data-fact]");
  if (owner) openFact(owner);
  else if (!event.target.closest(".pop")) closePop();
});
document.addEventListener("keydown", (event) => { if (event.key === "Escape") { const owner = popOwner; closePop(); owner?.focus(); } });

/* agents */
const seats = [...document.querySelectorAll(".seat")];
function showAgent(id) {
  const f = data.findings[id];
  seats.forEach((s) => s.setAttribute("aria-pressed", String(s.dataset.agent === id)));
  const state = f.stance ? `votes ${f.stance}` : { done: "reports, no vote", refused: "refuses by design", input: "waiting for data", model: "waiting for a model" }[f.status];
  $("detail").replaceChildren(...[
    el("h3", { textContent: `${id} ${f.role}` }),
    el("div", { className: "soft small", textContent: `${f.team}, ${state}` }),
    el("p", { textContent: f.headline }),
    f.method ? el("p", { className: "soft small", textContent: `Method: ${f.method}.` }) : null,
    f.evidence.length ? el("p", {}, ...f.evidence.filter((i) => data.facts[i]).map(cite)) : null,
  ].filter(Boolean));
}
seats.forEach((s) => s.addEventListener("click", () => showAgent(s.dataset.agent)));
showAgent("A011");

/* chart tooltips, for pointer and keyboard */
const tip = el("div", { className: "tip", hidden: true });
document.body.append(tip);
document.querySelectorAll("[data-tip]").forEach((mark) => {
  const show = () => {
    const box = mark.getBoundingClientRect();
    tip.textContent = mark.dataset.tip;
    tip.hidden = false;
    tip.style.left = `${box.left + box.width / 2 + scrollX}px`;
    tip.style.top = `${box.top + scrollY}px`;
  };
  const hide = () => { tip.hidden = true; };
  for (const [name, run] of [["pointerenter", show], ["pointerleave", hide], ["focus", show], ["blur", hide]]) mark.addEventListener(name, run);
});

/* fact table search */
$("find")?.addEventListener("input", (event) => {
  const words = event.target.value.toLowerCase().split(/\s+/).filter(Boolean);
  document.querySelectorAll(".all tbody tr").forEach((row) => { row.hidden = !words.every((w) => row.textContent.toLowerCase().includes(w)); });
});

/* valuation sliders */
if (data.model) {
  const knobs = ["growth", "margin", "wacc", "terminal"];
  const price = $("price");
  const base = { ...data.plans.base };
  const plan = () => Object.fromEntries(knobs.map((k) => [k, Number($(k).value) / 100]));
  const place = (id, value, top) => {
    const share = Math.min(value, top) / top, node = $(id);
    node.style.left = `${100 * share}%`;
    if (node.classList.contains("tag")) node.style.transform = share < 0.08 ? "none" : share > 0.92 ? "translateX(-100%)" : "translateX(-50%)";
  };
  function draw() {
    const now = plan(), changed = knobs.some((k) => Math.abs(now[k] - Number($(k).defaultValue) / 100) > 1e-9);
    /* The slider rounds to its step, so untouched knobs use the exact base value. */
    const exact = Object.fromEntries(knobs.map((k) => [k, Math.abs(now[k] - Number($(k).defaultValue) / 100) < 1e-9 ? base[k] : now[k]]));
    const shift = (kind) => Object.fromEntries(knobs.map((k) => [k, exact[k] + (data.plans[kind][k] - base[k])]));
    const values = { bear: valuePerShare(data.model, shift("bear")), base: valuePerShare(data.model, exact), bull: valuePerShare(data.model, shift("bull")) };
    const asked = Number(price.value) > 0 ? Number(price.value) : null;
    knobs.forEach((k) => { $(`${k}-out`).textContent = pct(exact[k]); });
    $("result").textContent = values.base === null ? "No value" : usd(values.base);
    $("gap").textContent = values.base === null ? "These assumptions never produce positive cash flow." : !asked ? "Enter a price to compare." : values.base >= asked ? `${pct(values.base / asked - 1, 0)} above the price` : `${pct(1 - values.base / asked, 0)} below the price`;
    $("reset").hidden = !changed && String(price.value) === price.defaultValue;

    const shown = ["bear", "base", "bull"].filter((k) => values[k] !== null);
    const top = 1.12 * Math.max(asked ?? 0, ...shown.map((k) => values[k]), 1);
    for (const kind of ["bear", "base", "bull"]) {
      const missing = values[kind] === null;
      $(`dot-${kind}`).hidden = $(`tag-${kind}`).hidden = missing;
      if (missing) continue;
      place(`dot-${kind}`, values[kind], top);
      place(`tag-${kind}`, values[kind], top);
      $(`tag-${kind}`).querySelector("b").textContent = usd(values[kind]);
    }
    /* Keep the outer labels only while there is room for them. */
    const near = (a, b) => values[a] !== null && values[b] !== null && Math.abs(values[a] - values[b]) / top < 0.13;
    $("tag-bear").hidden ||= near("bear", "base");
    $("tag-bull").hidden ||= near("bull", "base");
    const low = Math.min(...shown.map((k) => values[k])), high = Math.max(...shown.map((k) => values[k]));
    $("span").hidden = !shown.length;
    $("span").style.left = `${(100 * low) / top}%`;
    $("span").style.width = `${(100 * (high - low)) / top}%`;
    $("mark").hidden = $("tag-price").hidden = !asked;
    if (asked) {
      place("mark", asked, top); place("tag-price", asked, top);
      $("tag-price").querySelector("b").textContent = usd(asked);
    }
    drawBars(asked, exact);
  }
  function drawBars(asked, exact) {
    const implied = asked ? impliedGrowth(data.model, exact, asked) : null;
    const rows = data.history.map((h) => ({ ...h, on: false }));
    if (asked) rows.unshift({ label: `Priced in, next ${data.model.years} years`, value: implied, on: true });
    const values = rows.map((r) => r.value ?? 0), low = Math.min(0, ...values), high = Math.max(0.01, ...values), width = high - low;
    $("bars").replaceChildren(...rows.flatMap((r) => {
      const bar = el("div", { className: `fill${r.on ? " on" : ""}${(r.value ?? 0) < 0 ? " neg" : ""}` });
      if (r.value !== null) {
        bar.style.left = `${(100 * (Math.min(r.value, 0) - low)) / width}%`;
        bar.style.width = `${(100 * Math.abs(r.value)) / width}%`;
      } else bar.hidden = true;
      const text = r.value === null ? "no growth rate fits" : `${pct(r.value)} a year`;
      return [el("div", { className: r.on ? "on" : "", textContent: r.label }), el("div", { className: "track" }, bar), el("div", { className: `num${r.on ? " on" : ""}`, textContent: text })];
    }));
  }
  [...knobs.map($), price].forEach((input) => input.addEventListener("input", draw));
  $("reset").addEventListener("click", () => { [...knobs.map($), price].forEach((i) => { i.value = i.defaultValue; }); draw(); });
  draw();
}
