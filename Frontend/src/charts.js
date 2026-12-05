/** Editorial SVG charts using OKLCH design tokens (--chart-1 .. --chart-5). */

export function renderCashFlowChart(container, cashFlows) {
  if (!cashFlows || cashFlows.length === 0) {
    container.innerHTML = "";
    return;
  }

  const w = 700;
  const h = 175;
  const padL = 50;
  const padR = 16;
  const padT = 22;
  const padB = 28;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;

  const maxVal = Math.max(...cashFlows.map((c) => Number(c.total_cash_flow)), 1);
  const step = plotW / cashFlows.length;
  const barW = Math.max(3, Math.min(28, step * 0.65));

  const bars = cashFlows
    .map((cf, i) => {
      const total = Number(cf.total_cash_flow);
      const pv = Number(cf.present_value);
      const x = padL + i * step + (step - barW) / 2;
      const hTotal = (total / maxVal) * plotH;
      const hPv = (pv / maxVal) * plotH;
      const yTotal = padT + plotH - hTotal;
      const yPv = padT + plotH - hPv;
      const showLabel =
        cashFlows.length <= 16 ||
        i === 0 ||
        i === cashFlows.length - 1 ||
        i % Math.ceil(cashFlows.length / 8) === 0;
      return `
        <rect x="${x.toFixed(1)}" y="${yTotal.toFixed(1)}" width="${barW.toFixed(1)}" height="${hTotal.toFixed(1)}" fill="var(--muted)" stroke="var(--border)" rx="3">
          <title>${cf.payment_date}: Total CF ${total.toFixed(4)} | PV ${pv.toFixed(4)}</title>
        </rect>
        <rect x="${x.toFixed(1)}" y="${yPv.toFixed(1)}" width="${barW.toFixed(1)}" height="${hPv.toFixed(1)}" fill="var(--chart-1)" rx="3">
          <title>${cf.payment_date}: PV ${pv.toFixed(4)}</title>
        </rect>
        ${
          showLabel
            ? `<text x="${(x + barW / 2).toFixed(1)}" y="${h - 7}" text-anchor="middle" fill="var(--muted-foreground)" font-family="var(--font-mono)" font-size="9">${cf.payment_date.slice(2, 7)}</text>`
            : ""
        }
      `;
    })
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" class="w-full h-auto" role="img" aria-label="Cash-flow PV vs Total CF">
      <line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="var(--border)" />
      <text x="${padL - 8}" y="${padT + 8}" text-anchor="end" fill="var(--muted-foreground)" font-family="var(--font-mono)" font-size="9">${maxVal.toFixed(0)}</text>
      <text x="${padL - 8}" y="${padT + plotH}" text-anchor="end" fill="var(--muted-foreground)" font-family="var(--font-mono)" font-size="9">0</text>
      ${bars}
      <rect x="${w - 172}" y="4" width="8" height="8" fill="var(--chart-1)" rx="2"/>
      <text x="${w - 160}" y="12" fill="var(--muted-foreground)" font-family="var(--font-sans)" font-size="9.5">Present Value</text>
      <rect x="${w - 88}" y="4" width="8" height="8" fill="var(--muted)" stroke="var(--border)" rx="2"/>
      <text x="${w - 76}" y="12" fill="var(--muted-foreground)" font-family="var(--font-sans)" font-size="9.5">Total CF</text>
    </svg>
  `;
}

export function renderElasticityChart(container, params, result) {
  if (!params || !result) {
    container.innerHTML = "";
    return;
  }

  const p0 = Number(params.base_price);
  const q0 = Number(params.base_demand);
  const eps = Number(params.elasticity);
  const pEval = Number(result.evaluated_price);
  const qEval = Number(result.demanded_quantity);
  const pClear = result.clearing_price ? Number(result.clearing_price) : null;
  const qClear = result.clearing_demand ? Number(result.clearing_demand) : null;

  const pMin = Math.min(p0, pEval, pClear ?? p0) * 0.85;
  const pMax = Math.max(p0, pEval, pClear ?? p0) * 1.15;

  const pts = [];
  for (let i = 0; i <= 40; i++) {
    const p = pMin + ((pMax - pMin) * i) / 40;
    const q = q0 * Math.pow(p / p0, eps);
    pts.push({ p, q });
  }
  const qMin = Math.min(...pts.map((d) => d.q)) * 0.9;
  const qMax = Math.max(...pts.map((d) => d.q)) * 1.05;

  const w = 700;
  const h = 170;
  const padL = 62;
  const padR = 24;
  const padT = 20;
  const padB = 28;
  const mapX = (p) => padL + ((p - pMin) / (pMax - pMin || 1)) * (w - padL - padR);
  const mapY = (q) => padT + (1 - (q - qMin) / (qMax - qMin || 1)) * (h - padT - padB);

  const pathD = pts.map((d, i) => `${i === 0 ? "M" : "L"}${mapX(d.p).toFixed(1)},${mapY(d.q).toFixed(1)}`).join(" ");

  const rawMarkers = [
    { p: p0, q: q0, color: "var(--chart-5)", label: `Base (${p0.toFixed(2)})` },
    { p: pEval, q: qEval, color: "var(--chart-3)", label: `Eval (${pEval.toFixed(2)})` },
  ];
  if (pClear && qClear) {
    rawMarkers.push({ p: pClear, q: qClear, color: "var(--chart-1)", label: `Clear (${pClear.toFixed(2)})` });
  }

  rawMarkers.sort((a, b) => a.p - b.p);
  let lastX = -Infinity;
  let lastAbove = true;

  const markersSvg = rawMarkers
    .map((m) => {
      const cx = mapX(m.p);
      const cy = mapY(m.q);
      const close = cx - lastX < 105;
      const placeAbove = close ? !lastAbove : true;
      lastX = cx;
      lastAbove = placeAbove;

      const labelY = placeAbove ? Math.max(14, cy - 14) : Math.min(h - padB - 6, cy + 20);
      const anchor = cx > w - 120 ? "end" : cx < padL + 70 ? "start" : "middle";
      return `
        <line x1="${cx.toFixed(1)}" y1="${cy.toFixed(1)}" x2="${cx.toFixed(1)}" y2="${(placeAbove ? labelY + 3 : labelY - 10).toFixed(1)}" stroke="${m.color}" stroke-opacity="0.55" stroke-dasharray="2,2" />
        <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4.5" fill="${m.color}" stroke="var(--card)" stroke-width="1.5"/>
        <text x="${cx.toFixed(1)}" y="${labelY.toFixed(1)}" text-anchor="${anchor}" fill="${m.color}" font-family="var(--font-mono)" font-size="9.5" font-weight="600">${m.label}</text>
      `;
    })
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" class="w-full h-auto" role="img" aria-label="Demand Elasticity Curve">
      <line x1="${padL}" y1="${h - padB}" x2="${w - padR}" y2="${h - padB}" stroke="var(--border)" />
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${h - padB}" stroke="var(--border)" />
      <path d="${pathD}" fill="none" stroke="var(--accent)" stroke-width="2.2" />
      ${markersSvg}
      <text x="${w / 2}" y="${h - 7}" text-anchor="middle" fill="var(--muted-foreground)" font-family="var(--font-sans)" font-size="9.5">Clean Price P</text>
    </svg>
  `;
}

