import "./index.css";
import { renderCashFlowChart, renderElasticityChart } from "./charts.js";

const $ = (id) => document.getElementById(id);

let sampleCache = [];

function apiUrl(path) {
  const base = $("apiBaseInput").value.trim().replace(/\/+$/, "");
  return base ? `${base}${path}` : path;
}

function fmt(val, digits = 4) {
  if (val === null || val === undefined) return "—";
  const num = Number(val);
  return Number.isFinite(num)
    ? num.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits })
    : String(val);
}

// Theme management (Light paper-white default / Dark espresso-obsidian)
function applyTheme(theme) {
  const isDark = theme === "dark";
  document.documentElement.classList.toggle("dark", isDark);
  $("themeToggleBtn").textContent = isDark ? "Light Mode" : "Dark Mode";
  localStorage.setItem("yubi-theme", theme);
}

const savedTheme = localStorage.getItem("yubi-theme") || "light";
applyTheme(savedTheme);

$("themeToggleBtn").addEventListener("click", () => {
  const next = document.documentElement.classList.contains("dark") ? "light" : "dark";
  applyTheme(next);
});

async function checkHealth() {
  const badge = $("healthBadge");
  try {
    const res = await fetch(apiUrl("/api/health"));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    badge.className =
      "inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-accent text-accent-foreground shadow-2xs";
    badge.textContent = `Connected • prec=${data.precision}`;
  } catch {
    badge.className =
      "inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-destructive text-destructive-foreground shadow-2xs";
    badge.textContent = "API Offline";
  }
}

function syncModeVisibility() {
  const mode = $("pricingMode").value;
  $("flatYieldGroup").classList.toggle("hidden", mode !== "FLAT_YIELD");
  $("obsPriceGroup").classList.toggle("hidden", mode !== "SOLVE_YTM");
  $("obsTypeGroup").classList.toggle("hidden", mode !== "SOLVE_YTM");
  $("curveInterpGroup").classList.toggle("hidden", mode !== "ZERO_CURVE");
  $("curvePointsGroup").classList.toggle("hidden", mode !== "ZERO_CURVE");
  $("elasticityFields").classList.toggle("hidden", !$("enableElasticity").checked);
}

function buildInputPayload() {
  const bond = {
    bond_id: $("bondId").value.trim(),
    face_value: $("faceValue").value.trim(),
    coupon_rate: $("couponRate").value.trim(),
    coupon_frequency: Number($("couponFreq").value),
    issue_date: $("issueDate").value,
    maturity_date: $("maturityDate").value,
    day_count: $("dayCount").value,
    business_day_convention: $("bdc").value,
    end_of_month: $("endOfMonth").checked,
    equal_amortization: $("equalAmort").checked,
  };
  if ($("firstCouponDate").value) bond.first_coupon_date = $("firstCouponDate").value;
  if ($("penultimateCouponDate").value) bond.penultimate_coupon_date = $("penultimateCouponDate").value;

  const mode = $("pricingMode").value;
  const market = {
    settlement_date: $("settlementDate").value,
    pricing_mode: mode,
    credit_spread: $("creditSpread").value.trim() || "0",
  };
  if (mode === "FLAT_YIELD") {
    market.flat_yield = $("flatYield").value.trim();
  } else if (mode === "SOLVE_YTM") {
    market.observed_price = $("observedPrice").value.trim();
    market.observed_price_type = $("observedPriceType").value;
  } else if (mode === "ZERO_CURVE") {
    market.curve_interpolation = $("curveInterp").value;
    market.yield_curve = JSON.parse($("yieldCurveJson").value);
  }

  let elasticity = null;
  if ($("enableElasticity").checked) {
    elasticity = {
      base_price: $("elBasePrice").value.trim(),
      base_demand: $("elBaseDemand").value.trim(),
      elasticity: $("elEpsilon").value.trim(),
    };
    if ($("elTargetDemand").value.trim()) {
      elasticity.target_demand = $("elTargetDemand").value.trim();
    }
  }

  return { bond, market, elasticity };
}

function populateFormFromInput(inp) {
  const b = inp.bond;
  const m = inp.market;
  $("bondId").value = b.bond_id;
  $("faceValue").value = b.face_value;
  $("couponRate").value = b.coupon_rate;
  $("couponFreq").value = String(b.coupon_frequency);
  $("issueDate").value = b.issue_date;
  $("maturityDate").value = b.maturity_date;
  $("dayCount").value = b.day_count;
  $("bdc").value = b.business_day_convention;
  $("firstCouponDate").value = b.first_coupon_date || "";
  $("penultimateCouponDate").value = b.penultimate_coupon_date || "";
  $("endOfMonth").checked = Boolean(b.end_of_month);
  $("equalAmort").checked = Boolean(b.equal_amortization);

  $("settlementDate").value = m.settlement_date;
  $("pricingMode").value = m.pricing_mode;
  $("creditSpread").value = m.credit_spread ?? "0";
  if (m.flat_yield !== null && m.flat_yield !== undefined) $("flatYield").value = m.flat_yield;
  if (m.observed_price !== null && m.observed_price !== undefined) $("observedPrice").value = m.observed_price;
  if (m.observed_price_type) $("observedPriceType").value = m.observed_price_type;
  if (m.curve_interpolation) $("curveInterp").value = m.curve_interpolation;
  if (m.yield_curve) $("yieldCurveJson").value = JSON.stringify(m.yield_curve);

  if (inp.elasticity) {
    $("enableElasticity").checked = true;
    $("elBasePrice").value = inp.elasticity.base_price;
    $("elBaseDemand").value = inp.elasticity.base_demand;
    $("elEpsilon").value = inp.elasticity.elasticity;
    $("elTargetDemand").value = inp.elasticity.target_demand || "";
  } else {
    $("enableElasticity").checked = false;
  }
  syncModeVisibility();
}

function renderPricingResult(result, accountingOk, elasticityInput) {
  $("kpiClean").textContent = fmt(result.clean_price, 4);
  $("kpiAccrued").textContent = fmt(result.accrued_interest, 4);
  $("kpiDirty").textContent = fmt(result.dirty_price, 4);
  $("kpiYtm").textContent =
    result.yield_to_maturity !== null ? `${(Number(result.yield_to_maturity) * 100).toFixed(4)}%` : "N/A";
  $("kpiMacDur").textContent = fmt(result.risk.macaulay_duration, 4);
  $("kpiModDur").textContent = fmt(result.risk.modified_duration, 4);
  $("kpiDv01").textContent = fmt(result.risk.dv01, 5);
  $("kpiConv").textContent = fmt(result.risk.convexity, 3);

  const badge = $("accountingBadge");
  badge.className = accountingOk
    ? "inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-accent text-accent-foreground"
    : "inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-destructive text-destructive-foreground";
  badge.textContent = accountingOk ? "Identity: Clean + Accrued == Dirty" : "Identity Mismatch";

  const elCard = $("elasticityCard");
  if (result.elasticity) {
    elCard.classList.remove("hidden");
    $("elQty").textContent = fmt(result.elasticity.demanded_quantity, 0);
    $("elShift").textContent = `${fmt(result.elasticity.demand_shift, 0)} (${fmt(result.elasticity.demand_shift_pct, 2)}%)`;
    $("elClearPrice").textContent = fmt(result.elasticity.clearing_price, 4);
    $("elClearYtm").textContent =
      result.elasticity.clearing_yield !== null
        ? `${(Number(result.elasticity.clearing_yield) * 100).toFixed(4)}%`
        : "—";
    renderElasticityChart($("elasticityChart"), elasticityInput, result.elasticity);
  } else {
    elCard.classList.add("hidden");
  }

  $("cfCountBadge").textContent = `${result.cash_flows.length} periods`;
  renderCashFlowChart($("cashFlowChart"), result.cash_flows);
  $("cashFlowTbody").innerHTML = result.cash_flows
    .map(
      (cf) => `
      <tr class="border-b border-border/70 last:border-b-0 hover:bg-muted/50 transition-colors">
        <td class="py-2.5 px-3 text-left">${cf.period_index}</td>
        <td class="py-2.5 px-3 text-left">${cf.payment_date}</td>
        <td class="py-2.5 px-3 text-right">${fmt(cf.notional_start, 2)}</td>
        <td class="py-2.5 px-3 text-right">${fmt(cf.coupon_amount, 4)}</td>
        <td class="py-2.5 px-3 text-right">${fmt(cf.principal_amount, 2)}</td>
        <td class="py-2.5 px-3 text-right font-medium">${fmt(cf.total_cash_flow, 4)}</td>
        <td class="py-2.5 px-3 text-right text-muted-foreground">${fmt(cf.discount_factor, 6)}</td>
        <td class="py-2.5 px-3 text-right font-semibold">${fmt(cf.present_value, 4)}</td>
      </tr>`
    )
    .join("");
}

async function runSinglePrice() {
  const errBox = $("formError");
  errBox.classList.add("hidden");
  try {
    const payload = buildInputPayload();
    const res = await fetch(apiUrl("/api/price"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      const msg = data.details ? data.details.map((d) => `${d.loc.join(".")}: ${d.msg}`).join(" | ") : data.error;
      throw new Error(msg || `HTTP ${res.status}`);
    }
    renderPricingResult(data.result, data.accounting_identity_ok, payload.elasticity);
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  }
}

async function loadSamples() {
  try {
    const res = await fetch(apiUrl("/api/samples"));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    sampleCache = data.samples || [];

    const sel = $("samplePresetSelect");
    sel.innerHTML =
      `<option value="">Load Sample Bond...</option>` +
      sampleCache.map((s, i) => `<option value="${i}">${s.input.bond.bond_id}</option>`).join("");

    $("batchMeta").innerHTML = `
      <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-accent text-accent-foreground">Invariants: ${data.invariants.status} (${data.invariants.checked_bonds} bonds)</span>
      <span class="font-mono text-xs text-muted-foreground tabular-nums">SHA-256: ${data.invariants.sha256.slice(0, 20)}...</span>
    `;

    $("portfolioTbody").innerHTML = sampleCache
      .map(({ result: r }) => {
        const ytm = r.yield_to_maturity !== null ? `${(Number(r.yield_to_maturity) * 100).toFixed(4)}%` : "N/A";
        const clearP = r.elasticity?.clearing_price ? fmt(r.elasticity.clearing_price, 4) : "—";
        return `
          <tr class="border-b border-border/70 last:border-b-0 hover:bg-muted/50 transition-colors">
            <td class="py-2.5 px-3 text-left font-medium">${r.bond_id}</td>
            <td class="py-2.5 px-3 text-left text-muted-foreground">${r.pricing_mode}</td>
            <td class="py-2.5 px-3 text-right">${fmt(r.clean_price, 4)}</td>
            <td class="py-2.5 px-3 text-right">${fmt(r.accrued_interest, 4)}</td>
            <td class="py-2.5 px-3 text-right">${fmt(r.dirty_price, 4)}</td>
            <td class="py-2.5 px-3 text-right font-semibold">${ytm}</td>
            <td class="py-2.5 px-3 text-right">${fmt(r.risk.modified_duration, 4)}</td>
            <td class="py-2.5 px-3 text-right">${fmt(r.risk.dv01, 5)}</td>
            <td class="py-2.5 px-3 text-right">${fmt(r.risk.convexity, 3)}</td>
            <td class="py-2.5 px-3 text-right">${clearP}</td>
          </tr>`;
      })
      .join("");
  } catch (err) {
    $("batchMeta").innerHTML = `<span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-destructive text-destructive-foreground">Failed to load samples: ${err.message}</span>`;
  }
}

async function runBench() {
  const btn = $("runBenchBtn");
  const errBox = $("benchError");
  errBox.classList.add("hidden");
  btn.disabled = true;
  btn.textContent = "Running...";
  try {
    const res = await fetch(apiUrl("/api/bench"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        count: Number($("benchCount").value),
        workers: Number($("benchWorkers").value),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    const b = data.benchmark;
    $("benchThroughput").textContent = `${fmt(b.throughput_bonds_per_sec, 2)} bonds/s`;
    $("benchElapsed").textContent = `${b.elapsed_sec} s`;
    $("benchP50").textContent = `${b.p50_us} us`;
    $("benchP95").textContent = `${b.p95_us} us`;
    $("benchP99").textContent = `${b.p99_us} us`;
    $("benchMean").textContent = `${b.mean_us} us`;
    $("benchSha").textContent = b.sha256;
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = "Run Benchmark";
  }
}

document.querySelectorAll("[data-tab]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("[data-tab]").forEach((t) => {
      t.classList.remove("bg-primary", "text-primary-foreground", "shadow-2xs");
      t.classList.add("text-muted-foreground");
    });
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
    btn.classList.add("bg-primary", "text-primary-foreground", "shadow-2xs");
    btn.classList.remove("text-muted-foreground");
    $(`tab-${btn.dataset.tab}`).classList.remove("hidden");
  });
});

$("pricingMode").addEventListener("change", syncModeVisibility);
$("enableElasticity").addEventListener("change", syncModeVisibility);
$("priceBtn").addEventListener("click", runSinglePrice);
$("loadSamplesBtn").addEventListener("click", loadSamples);
$("runBenchBtn").addEventListener("click", runBench);
$("apiBaseInput").addEventListener("change", () => {
  checkHealth();
  loadSamples();
});
$("samplePresetSelect").addEventListener("change", (e) => {
  if (e.target.value === "") return;
  const item = sampleCache[Number(e.target.value)];
  if (item) {
    populateFormFromInput(item.input);
    runSinglePrice();
  }
});

syncModeVisibility();
checkHealth();
loadSamples();
runSinglePrice();

