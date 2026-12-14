import { api, connect, esc, fmt as fmtEn, label, piece } from "./common.js";
import { DEFAULT_LANG, getLang, pick, setLang, t } from "./i18n.js";
import { printReceipt } from "./print.js";

// French writes amounts as "7,99 €"; English as "€7.99".
const fmt = (c) => getLang() === "fr"
  ? (c < 0 ? "-" : "") + Math.floor(Math.abs(c) / 100) + "," + String(Math.abs(c) % 100).padStart(2, "0") + " €"
  : fmtEn(c);

const $ = (id) => document.getElementById(id);
const screen = $("screen");
let S = null;          // latest state from the server
let built = null;      // which screen is currently built
let catalog = [];
let lastMsg = 0;
let doneTimer = null;

const act = (path, body) => api(path, body ?? {}).catch((e) => toast(pick(e.message, e.fr), "error"));
const itemName = (i) => pick(i.name, i.name_fr);
const fmtWeight = (g) => {
  if (Math.abs(g) >= 1000) {
    const kg = (g / 1000).toFixed(2);
    return (getLang() === "fr" ? kg.replace(".", ",") : kg) + " kg";
  }
  return `${g} g`;
};
const fmtRate = (bps) => {
  const pct = (bps / 100).toFixed(2).replace(/\.?0+$/, "");
  return (getLang() === "fr" ? pct.replace(".", ",") : pct) + "%";
};

function closeCardModal() {
  const m = $("cardModal");
  if (m) m.remove();
}

function openCardModal(amount) {
  closeCardModal();
  const limit = S?.session?.nfc_limit || 5000;
  const allowNfc = amount <= limit;
  const modal = document.createElement("div");
  modal.id = "cardModal";
  modal.className = "signin";
  modal.innerHTML = `
    <div class="card card-modal-box" role="dialog" aria-modal="true">
      <h2>${esc(t("cbTitle"))}</h2>
      <div class="muted">${esc(t("cbAmount"))}</div>
      <div class="due num">${esc(fmt(amount))}</div>
      ${allowNfc ? "" : `<p class="muted" style="margin:0">${esc(t("cbOverLimit"))}</p>`}
      <div class="actions">
        <button class="primary big" id="cbNfc" ${allowNfc ? "" : "disabled"}>${esc(t("cbNfc"))}</button>
        <button class="big" id="cbEmv">${esc(t("cbEmv"))}</button>
      </div>
      <form id="cbPinForm" ${allowNfc ? "hidden" : ""} style="display:flex;flex-direction:column;gap:10px">
        <label class="muted" for="cbPin">${esc(t("cbPinLabel"))}</label>
        <input id="cbPin" class="pin-input" type="password" inputmode="numeric" maxlength="4" autocomplete="off" placeholder="••••">
        <p class="muted" id="cbPinErr" style="margin:0;min-height:1.1em"></p>
        <button class="primary big" type="submit">${esc(t("cbConfirm"))}</button>
      </form>
      <button id="cbCancel">${esc(t("cbCancel"))}</button>
    </div>`;
  document.body.appendChild(modal);
  $("cbCancel").onclick = closeCardModal;
  $("cbNfc").onclick = () => {
    closeCardModal();
    act("/api/pay/card", { method: "nfc" });
  };
  $("cbEmv").onclick = () => {
    $("cbPinForm").hidden = false;
    $("cbPin").focus();
  };
  $("cbPinForm").onsubmit = (e) => {
    e.preventDefault();
    const pin = $("cbPin").value.trim();
    if (!/^\d{4}$/.test(pin)) {
      $("cbPinErr").textContent = t("cbPinInvalid");
      $("cbPin").focus();
      return;
    }
    closeCardModal();
    act("/api/pay/card", { method: "emv_pin", pin });
  };
  if (!allowNfc) $("cbPin").focus();
}

function toast(text, level = "info") {
  const el = $("toast");
  el.textContent = text;
  el.className = "show " + level;
  clearTimeout(el._h);
  el._h = setTimeout(() => (el.className = ""), 3500);
}

// ---------------------------------------------------------------- scanning
function buildScanning() {
  const groups = {};
  for (const p of catalog.filter((p) => p.lookup)) (groups[pick(p.lookup, p.lookup_fr)] ||= []).push(p);
  screen.innerHTML = `
    <section class="card basket">
      <h2>${t("basket")}</h2>
      <div class="lines" id="lines"></div>
      <div class="scale-bar" id="scaleBar" hidden></div>
      <div class="total-row"><span>${t("total")}</span><span class="amount num" id="total"></span></div>
      <div class="muted num vat-line" id="vatLine"></div>
    </section>
    <section class="side">
      <div class="card scan">
        <h2>${t("scanTitle")}</h2>
        <input id="code" placeholder="${t("scanPlaceholder")}" autocomplete="off">
      </div>
      <div class="card">
        <h2>${t("noBarcode")}</h2>
        <div class="lookup">
          ${Object.entries(groups).map(([g, ps]) => `<h3>${esc(g)}</h3>` + ps.map((p) =>
            `<button data-code="${esc(p.code)}">${esc(itemName(p))}<small>${fmt(p.price)}</small></button>`).join("")).join("")}
        </div>
      </div>
      <div class="pay" id="pay"></div>
    </section>`;
  const input = $("code");
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && input.value.trim()) {
      act("/api/scan", { code: input.value.trim() });
      input.value = "";
    }
  });
  screen.querySelectorAll(".lookup button").forEach((b) => (b.onclick = () => act("/api/scan", { code: b.dataset.code })));
  input.focus();
}

function updateScanning() {
  const s = S.session;
  $("lines").innerHTML = s.items.length || s.vouchers_in.length
    ? s.items.map((i) => `
        <div class="line">
          <div>${esc(itemName(i))}<div class="muted num">${fmt(i.price)} ${t("each")}${i.weight_g ? ` · ${fmtWeight(i.weight_g * i.qty)}` : ""}</div></div>
          <div class="qty">
            <button data-q="${esc(i.code)}" data-d="-1">−</button>
            <span class="num">${i.qty}</span>
            <button data-q="${esc(i.code)}" data-d="1">+</button>
          </div>
          <div class="price num">${fmt(i.price * i.qty)}</div>
        </div>`).join("") +
      s.vouchers_in.map((v) => `
        <div class="line voucher"><div>${t("voucher")} ${esc(v.code)}</div><div></div><div class="price num">${fmt(-v.amount)}</div></div>`).join("")
    : `<div class="empty">${t("emptyBasket")}</div>`;
  $("lines").querySelectorAll("button[data-q]").forEach((b) => (b.onclick = () => {
    const item = s.items.find((i) => i.code === b.dataset.q);
    act("/api/qty", { code: item.code, qty: item.qty + Number(b.dataset.d) });
  }));

  const scale = s.scale;
  const scaleBar = $("scaleBar");
  if (scale && scale.enabled) {
    const labelByStatus = {
      ok: t("scaleOk"),
      missing: t("scaleMissing"),
      unexpected: t("scaleUnexpected"),
      fault: t("scaleFault"),
    };
    const showOwnBag = !s.items.length && !scale.fault && scale.measured_g > 0 && scale.measured_g <= 500;
    scaleBar.hidden = false;
    scaleBar.className = `scale-bar status-${scale.status}`;
    scaleBar.innerHTML = `
      <div class="scale-meta">
        <span class="scale-state">${esc(t("scaleTitle"))} · ${esc(labelByStatus[scale.status] || scale.status)}</span>
        <span class="muted num">${esc(t("scaleMeasured"))}: ${fmtWeight(scale.measured_g)} / ${esc(t("scaleExpected"))}: ${fmtWeight(scale.expected_g)}</span>
      </div>
      ${showOwnBag ? `<button id="ownBag">${esc(t("ownBag"))}</button>` : ""}`;
    $("ownBag") && ($("ownBag").onclick = () => act("/api/scale/own-bag"));
  } else {
    scaleBar.hidden = true;
  }

  $("total").textContent = fmt(s.vouchers_in.length ? s.remaining : s.total);
  $("vatLine").textContent = s.items.length && s.vat
    ? `${t("subtotalHt")}: ${fmt(s.vat.ht)} · ${t("totalVat")}: ${fmt(s.vat.vat)}`
    : "";

  const empty = !s.items.length;
  const scaleLocked = Boolean(scale && scale.locked);
  $("pay").innerHTML = !empty && s.remaining === 0
    ? `<button class="primary big wide" id="finish" ${scaleLocked ? "disabled" : ""}>${t("finishVoucher")}</button>`
    : `<button class="primary big" id="cash" ${empty || scaleLocked ? "disabled" : ""}>${t("payCash")}</button>
       <button class="primary big" id="card" ${empty || scaleLocked ? "disabled" : ""}>${t("payCard")}</button>
       <button class="danger wide" id="clear" ${empty && !s.vouchers_in.length ? "disabled" : ""}>${t("clearBasket")}</button>`;
  $("cash") && ($("cash").onclick = () => act("/api/pay/cash"));
  $("card") && ($("card").onclick = () => openCardModal(s.remaining));
  $("clear") && ($("clear").onclick = () => act("/api/cancel"));
  $("finish") && ($("finish").onclick = () => act("/api/pay/finish"));
}

// ---------------------------------------------------------------- cash
function buildCash() {
  screen.innerHTML = `
    <section class="card paybox">
      <div class="muted">${t("leftToPay")}</div>
      <div class="due num" id="due"></div>
      <div class="figures">
        <div><span class="muted">${t("total")}</span><b class="num" id="ftotal"></b></div>
        <div><span class="muted">${t("cashIn")}</span><b class="num" id="fcash"></b></div>
      </div>
      <div>
        <div class="muted" style="margin-bottom:10px">${t("canTake")}</div>
        <div class="accepts" id="accepts"></div>
      </div>
      <p class="muted hint" id="hint"></p>
      <div class="inserted" id="inserted"></div>
      <div class="actions" id="cashActions"></div>
    </section>`;
}

function updateCash() {
  const s = S.session;
  $("due").textContent = fmt(s.remaining);
  $("ftotal").textContent = fmt(s.total - s.vouchers_in.reduce((a, v) => a + v.amount, 0));
  $("fcash").textContent = fmt(s.cash_total);
  $("accepts").innerHTML = S.accepted_now.map((a) => piece(a.denom, a.ok ? "" : "off")).join("");
  const refused = S.accepted_now.filter((a) => !a.ok).map((a) => label(a.denom));
  const list = refused.length > 6 ? "" : " " + t("notTaken") + refused.join(", ") + ".";
  $("hint").textContent = !refused.length
    ? t("hintOk")
    : (S.devices.dispenser_fault ? t("hintFault") : t("hintLow")) + list;
  $("inserted").innerHTML = s.cash_in.map((d) => piece(d)).join("");
  $("cashActions").innerHTML = `
    <button class="big" id="restCard">${s.cash_in.length ? t("restCard") : t("cardInstead")}</button>
    ${s.cash_in.length
      ? `<button class="big danger" id="refund">${t("cancelRefund")}${fmt(s.cash_total)}</button>`
      : `<button class="big" id="back">${t("backBasket")}</button>`}`;
  $("restCard").onclick = () => openCardModal(s.remaining);
  $("refund") && ($("refund").onclick = () => act("/api/cancel"));
  $("back") && ($("back").onclick = () => act("/api/back"));
}

// ---------------------------------------------------------------- simple screens
function buildWaiting(title, sub) {
  screen.innerHTML = `
    <section class="card paybox" style="justify-content:center">
      <div class="spinner"></div>
      <div class="due" style="font-size:2rem">${title}</div>
      <p class="muted">${sub}</p>
    </section>`;
}

function buildDone() {
  const s = S.session;
  const given = s.change_given.reduce((a, c) => a + c.denom * c.count, 0);
  const lines = s.items.map((i) => `<div><span>${i.qty} x ${esc(itemName(i))}</span><span>${fmt(i.price * i.qty)}</span></div>`).join("");
  const vatLines = s.vat && s.vat.rates
    ? s.vat.rates.map((r) => `<div><span>${esc(t("vatRate", fmtRate(r.bps)))} (${esc(t("subtotalHt"))} ${fmt(r.ht)})</span><span>${fmt(r.vat)}</span></div>`).join("")
      + `<div><span>${esc(t("subtotalHt"))}</span><span>${fmt(s.vat.ht)}</span></div>`
      + `<div><span>${esc(t("totalVat"))}</span><span>${fmt(s.vat.vat)}</span></div>`
    : "";
  const cardMethodLabel = s.card_method === "nfc" ? ` (${t("cardMethodNfc")})`
    : (s.card_method === "emv_pin" ? ` (${t("cardMethodEmv")})` : "");
  const pays = [
    ...s.vouchers_in.map((v) => `<div><span>${t("voucher")} ${esc(v.code)}</span><span>${fmt(v.amount)}</span></div>`),
    s.cash_total ? `<div><span>${t("cash")}</span><span>${fmt(s.cash_total)}</span></div>` : "",
    s.card_paid ? `<div><span>${t("card")}${esc(cardMethodLabel)}</span><span>${fmt(s.card_paid)}</span></div>` : "",
    s.change_due ? `<div><span>${s.cancelled ? t("refund") : t("change")}</span><span>${fmt(given)}</span></div>` : "",
    s.voucher_out ? `<div><span>${t("voucher")} ${esc(s.voucher_out.code)}</span><span>${fmt(s.voucher_out.amount)}</span></div>` : "",
  ].join("");
  screen.innerHTML = `
    <section class="card paybox">
      <div class="due" style="font-size:2.4rem">${s.cancelled ? t("cancelled") : t("thanks")}</div>
      ${s.change_given.length ? `
        <div><div class="muted" style="margin-bottom:8px">${s.cancelled ? t("takeMoney") : t("takeChange")}<b>${fmt(given)}</b></div>
        <div class="inserted">${s.change_given.flatMap((c) => Array(c.count).fill(piece(c.denom))).join("")}</div></div>` : ""}
      ${s.voucher_out ? `
        <div class="voucher-box">
          <div class="muted">${t("voucherWhy", fmt(s.voucher_out.amount))}</div>
          <div class="code">${esc(s.voucher_out.code)}</div>
          <div class="muted">${t("voucherUse")}</div>
        </div>` : ""}
      ${s.cancelled ? "" : `<div class="receipt">${lines}<hr><div><b>${t("total")}</b><b>${fmt(s.total)}</b></div>${vatLines ? `<hr>${vatLines}` : ""}<hr>${pays}</div>`}
      <button class="primary big" id="again">${t("newShop")}</button>
      <p class="muted">${t("resets")}</p>
    </section>`;
  $("again").onclick = () => act("/api/new");
  clearTimeout(doneTimer);
  doneTimer = setTimeout(() => S.session.state === "done" && act("/api/new"), s.voucher_out ? 45000 : 20000);
}

// ---------------------------------------------------------------- dispatch
function render(force = false) {
  const s = S.session;
  if (s.state !== "scanning" && s.state !== "cash") closeCardModal();
  const key = s.state + ":" + s.id + ":" + getLang();
  if (key !== built || force) {
    clearTimeout(doneTimer);
    built = key;
    if (s.state === "scanning") buildScanning();
    else if (s.state === "cash") buildCash();
    else if (s.state === "card") buildWaiting(t("cardTitle"), t("cardSub", fmt(s.remaining)));
    else if (s.state === "dispensing") buildWaiting(s.cancelled ? t("returning") : t("paying"), t("comingOut", fmt(s.change_due)));
    else if (s.state === "done") buildDone();
  }
  if (s.state === "scanning") updateScanning();
  if (s.state === "cash") updateCash();

  if (S.message && S.message.id !== lastMsg) {
    lastMsg = S.message.id;
    toast(pick(S.message.text, S.message.text_fr), S.message.level);
  }
  renderSim();
}

// ---------------------------------------------------------------- language
let sessionId = null;
function showLangButton() {
  $("langToggle").textContent = t("switchTo");
  document.documentElement.lang = getLang();
  document.title = getLang() === "fr" ? "CashLane · Caisse automatique" : "CashLane · Self checkout";
  document.querySelectorAll("[data-t]").forEach((el) => (el.textContent = t(el.dataset.t)));
  if (catalog.length) buildScanChips();
  if (S) renderSim();
  if ($("simPaper").dataset.paper) showPaper($("simPaper").dataset.paper === "1");
}
$("langToggle").onclick = () => {
  setLang(getLang() === "fr" ? "en" : "fr");
  showLangButton();
  act("/api/lang", { lang: getLang() });  // so the receipt prints in it too
  if (S) render(true);
};

// ---------------------------------------------------------------- simulator
function buildSim() {
  const notes = [20000, 10000, 5000, 2000, 1000, 500];
  const coins = [200, 100, 50, 20, 10, 5, 2, 1];
  const tray = (el, list) => {
    el.innerHTML = list.map((d) => `<button data-d="${d}" title="${t("simInsert", label(d))}">${piece(d)}</button>`).join("");
    el.querySelectorAll("button").forEach((b) => (b.onclick = () => act("/api/sim/insert", { denom: Number(b.dataset.d) })));
  };
  tray($("simNotes"), notes);
  tray($("simCoins"), coins);
  $("simFake").onclick = () => act("/api/sim/insert", { denom: 2000, fake: true });
  $("simJam").onclick = () => act("/api/sim/jam", { on: !S.devices.dispenser_jam_next });
  $("simCard").onclick = () => act("/api/sim/card", { on: S.devices.card_mode !== "approve" });
  $("simPaper").onclick = async () => {
    const r = await api("/api/sim/paper", { on: $("simPaper").dataset.paper !== "1" });
    showPaper(r.paper);
  };
  api("/api/sim/receipt").then((r) => showPaper(r.paper));
  buildScanChips();
  buildScaleSim();
  $("simToggle").onclick = () => $("kiosk").classList.toggle("with-sim");
}

function buildScaleSim() {
  $("simScaleBtns").innerHTML = `
    <button id="simScaleMatch">${esc(t("simScaleMatch"))}</button>
    <button id="simScaleBag">${esc(t("simScaleBag"))}</button>
    <button id="simScaleExtra">${esc(t("simScaleExtra"))}</button>
    <button id="simScaleRemove">${esc(t("simScaleRemove"))}</button>
    <button id="simScaleEmpty">${esc(t("simScaleEmpty"))}</button>
    <button id="simScaleFault">${esc(t("simScaleFault"))}</button>`;
  $("simScaleMatch").onclick = () => act("/api/sim/scale/match");
  $("simScaleBag").onclick = () => act("/api/sim/scale/delta", { grams: 150 });
  $("simScaleExtra").onclick = () => act("/api/sim/scale/delta", { grams: 250 });
  $("simScaleRemove").onclick = () => act("/api/sim/scale/delta", { grams: -250 });
  $("simScaleEmpty").onclick = () => act("/api/sim/scale/clear");
  $("simScaleFault").onclick = () => act("/api/sim/scale/fault", { on: !S?.devices?.scale_fault });
}

function buildScanChips() {
  const scan = catalog.filter((p) => p.barcode).slice(0, 8);
  $("simScan").innerHTML = scan.map((p) => `<button class="sim-chip" data-b="${p.barcode}">${esc(itemName(p))}</button>`).join("");
  $("simScan").querySelectorAll("button").forEach((b) => (b.onclick = () => act("/api/scan", { code: b.dataset.b })));
}

function showPaper(on) {
  $("simPaper").dataset.paper = on ? "1" : "0";
  $("simPaper").textContent = on ? t("simPaperOn") : t("simPaperOff");
  $("simPaper").classList.toggle("on", !on);
}

let receiptsSeen = -1;
let lastReceipt = null;
async function refreshReceipt() {
  const r = await api("/api/sim/receipt");
  if (r.count !== receiptsSeen) {
    receiptsSeen = r.count;
    lastReceipt = r;
    $("simReceipt").textContent = r.text;
    $("simPrint").hidden = !r.text;
  }
}
$("simPrint").onclick = () => lastReceipt && printReceipt(lastReceipt.text, lastReceipt.qr);

function renderSim() {
  if (S.session.state === "done") setTimeout(refreshReceipt, 300);
  const d = S.devices;
  $("simJam").classList.toggle("on", d.dispenser_jam_next);
  $("simJam").textContent = d.dispenser_jam_next ? t("simJamOn") : t("simJam");
  $("simFault").textContent = d.dispenser_fault ? t("simFault", pick(d.dispenser_fault, d.dispenser_fault_fr)) : "";
  $("simCard").classList.toggle("on", d.card_mode !== "approve");
  $("simCard").textContent = d.card_mode === "approve" ? t("simCardOk") : t("simCardNo");
  const scale = S.session.scale;
  if ($("simScaleBtns").children.length) {
    $("simScaleMatch").textContent = t("simScaleMatch");
    $("simScaleBag").textContent = t("simScaleBag");
    $("simScaleExtra").textContent = t("simScaleExtra");
    $("simScaleRemove").textContent = t("simScaleRemove");
    $("simScaleEmpty").textContent = t("simScaleEmpty");
    $("simScaleFault").classList.toggle("on", Boolean(d.scale_fault));
    $("simScaleFault").textContent = d.scale_fault ? t("simScaleFaultOn") : t("simScaleFault");
  }
  $("simScaleReadout").textContent = scale && scale.enabled
    ? `${t("scaleMeasured")}: ${fmtWeight(scale.measured_g)} / ${t("scaleExpected")}: ${fmtWeight(scale.expected_g)}`
    : "";
}

// ---------------------------------------------------------------- start
catalog = await api("/api/catalog");
buildSim();
showLangButton();
connect((state) => {
  // Every new customer starts in the default language.
  if (sessionId && state.session.id !== sessionId) {
    setLang(DEFAULT_LANG);
    showLangButton();
  }
  sessionId = state.session.id;
  S = state;
  $("lane").textContent = getLang() === "fr" ? state.lane.replace(/^Lane /, "Caisse ") : state.lane;
  render();
}, (up) => $("link").classList.toggle("on", up));
