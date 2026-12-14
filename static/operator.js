import { api, connect, esc, fmt as fmtEn, label, piece } from "./common.js";

const $ = (id) => document.getElementById(id);

// ------------------------------------------------------------ language
// Staff choose their language once; it is remembered on this device.
const T = {
  fr: {
    switchTo: "English", staff: "personnel", signOut: "Déconnexion", signInTitle: "Connexion du personnel",
    signIn: "Se connecter", salesToday: "Ventes du jour", ofCash: "Dont espèces (monnaie déduite)",
    ofCard: "Dont carte", float: "Fonds de caisse rendable", inBox: "Dans le coffre fermé",
    recyclers: "Monnayeurs de rendu", piece: "Pièce", count: "Nombre", level: "Niveau",
    topUp: "Remettre le fonds standard", emptyBox: "Vider le coffre", clearFaults: "Marquer les pannes comme traitées",
    attention: "À traiter", cashbox: "Coffre", activity: "Activité", fill: "Remplir",
    sales: (n) => `${n} vente${n > 1 ? "s" : ""}`, allGood: "Tout va bien.", boxEmpty: "Vide.",
    boxPieces: (n, c) => `${n} pièces sur ${c}`,
    logOk: (n) => `Journal des ventes intact : ${n} enregistrements scellés.`,
    logBad: (w) => `Journal des ventes rompu : ${({
      "record changed after it was written": "enregistrement modifié après écriture",
      "chain broken (record removed or reordered)": "chaîne rompue (enregistrement supprimé ou déplacé)",
      "not valid JSON": "ligne illisible",
    })[w] || w}.`,
    confirmEmpty: "Confirmer que le coffre a été vidé ?",
    states: { scanning: "Client en train de scanner", cash: "Client paie en espèces", card: "Paiement par carte", dispensing: "Rendu de monnaie", done: "Vente terminée" },
    empty: (d) => `${d} est vide. La caisse refuse les billets qui demanderaient ces pièces en monnaie.`,
    low: (d) => `${d} est presque vide.`,
    full: (d) => `Le monnayeur ${d} est plein. Les suivantes vont au coffre.`,
    cashbox_full: () => "Le coffre est presque plein. Videz-le bientôt.",
    scaleTitle: "Balance d'ensachage",
    approveScale: "Valider le poids",
    tareScale: "Tarer la balance",
    scaleStatus: (m, e, st, ov) => `Mesuré : ${m} g / Attendu : ${e} g · État : ${st} · Validations : ${ov}`,
    scaleStates: { ok: "OK", missing: "Article manquant", unexpected: "Poids inattendu", fault: "Panne" },
    scaleOff: "Balance désactivée.",
  },
  en: {
    switchTo: "Français", staff: "staff", signOut: "Sign out", signInTitle: "Staff sign in",
    signIn: "Sign in", salesToday: "Sales today", ofCash: "Of which cash (net of change)",
    ofCard: "Of which card", float: "Change float in recyclers", inBox: "In the locked cashbox",
    recyclers: "Change recyclers", piece: "Piece", count: "Count", level: "Level",
    topUp: "Top up to standard float", emptyBox: "Empty the cashbox", clearFaults: "Mark faults as dealt with",
    attention: "Needs attention", cashbox: "Cashbox", activity: "Activity", fill: "Fill",
    sales: (n) => `${n} sale${n === 1 ? "" : "s"}`, allGood: "All good.", boxEmpty: "Empty.",
    boxPieces: (n, c) => `${n} of ${c} pieces`,
    logOk: (n) => `Sales log intact: ${n} sealed records.`,
    logBad: (w) => `Sales log broken: ${w}.`,
    confirmEmpty: "Mark the cashbox as emptied?",
    states: { scanning: "Customer scanning", cash: "Customer paying cash", card: "Card payment", dispensing: "Paying out", done: "Sale finished" },
    empty: (d) => `${d} is empty. The machine refuses notes that would need it as change.`,
    low: (d) => `${d} is running low.`,
    full: (d) => `${d} recycler is full. New ones go to the cashbox.`,
    cashbox_full: () => "Cashbox is nearly full. Empty it soon.",
    scaleTitle: "Bagging scale",
    approveScale: "Approve weight",
    tareScale: "Tare scale",
    scaleStatus: (m, e, st, ov) => `Measured: ${m} g / Expected: ${e} g · Status: ${st} · Overrides: ${ov}`,
    scaleStates: { ok: "OK", missing: "Item missing", unexpected: "Unexpected item", fault: "Fault" },
    scaleOff: "Scale disabled.",
  },
};
let lang = localStorage.getItem("staffLang") || "fr";
const t = (k, ...a) => { const v = T[lang][k]; return typeof v === "function" ? v(...a) : v; };
const fmt = (c) => lang === "fr"
  ? (c < 0 ? "-" : "") + Math.floor(Math.abs(c) / 100) + "," + String(Math.abs(c) % 100).padStart(2, "0") + " €"
  : fmtEn(c);
let last = null;

function applyLang() {
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-t]").forEach((el) => (el.textContent = t(el.dataset.t)));
  $("langToggle").textContent = t("switchTo");
  $("pin").placeholder = lang === "fr" ? "Code PIN" : "PIN";
  document.title = lang === "fr" ? "CashLane · Personnel" : "CashLane · Staff";
  if (last) render(last);
}
$("langToggle").onclick = () => {
  lang = lang === "fr" ? "en" : "fr";
  localStorage.setItem("staffLang", lang);
  applyLang();
};

// ------------------------------------------------------------ sign in and feed
const errText = (e) => (lang === "fr" && e.fr ? e.fr : e.message);
const act = (path, body) => api(path, body ?? {}).catch((e) => (e.status === 401 ? askPin() : alert(errText(e))));

let feed = null;
function startFeed() {
  if (feed) feed.close();
  feed = connect(render, (up) => $("link").classList.toggle("on", up), {
    path: "/ws/staff",
    token: sessionStorage.getItem("staffToken"),
    onRefused: () => askPin(),
  });
}

function askPin(msg = "") {
  if (feed) { feed.close(); feed = null; }
  sessionStorage.removeItem("staffToken");
  $("signin").hidden = false;
  $("signinMsg").textContent = msg;
  $("pin").value = "";
  $("pin").focus();
}

$("signinForm").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const { token } = await api("/api/staff/login", { pin: $("pin").value });
    sessionStorage.setItem("staffToken", token);
    $("signin").hidden = true;
    startFeed();
  } catch (err) {
    askPin(errText(err));
  }
};
$("signout").onclick = async () => {
  await api("/api/staff/logout", {}).catch(() => 0);
  askPin();
};

// ------------------------------------------------------------ screen
function render(S) {
  last = S;
  $("lane").textContent = lang === "fr" ? S.lane.replace(/^Lane /, "Caisse ") : S.lane;
  $("laneState").textContent = t("states")[S.session.state] || S.session.state;
  const inv = S.inventory;
  $("sSales").textContent = `${fmt(S.today.sales)} · ${t("sales", S.today.count)}`;
  $("sCash").textContent = fmt(S.today.cash);
  $("sCard").textContent = fmt(S.today.card);
  $("sFloat").textContent = fmt(inv.recycler_value);
  $("sBox").textContent = fmt(inv.cashbox_value);

  $("levels").innerHTML = inv.recyclers.map((r) => {
    const pct = Math.round((100 * r.count) / r.capacity);
    const cls = r.count === 0 ? "empty" : r.count < r.low ? "low" : "";
    return `<tr>
      <td>${piece(r.denom)}</td>
      <td class="num">${r.count} / ${r.capacity}</td>
      <td><div class="meter ${cls}"><i style="width:${pct}%"></i></div></td>
      <td class="row-tools"><button data-d="${r.denom}" data-n="10">+10</button> <button data-d="${r.denom}" data-n="-1">${t("fill")}</button></td>
    </tr>`;
  }).join("");
  $("levels").querySelectorAll("button").forEach((b) => (b.onclick = () => {
    const r = inv.recyclers.find((x) => x.denom === Number(b.dataset.d));
    const n = Number(b.dataset.n) < 0 ? r.capacity - r.count : Number(b.dataset.n);
    act("/api/op/refill", { denom: r.denom, count: n });
  }));

  $("alerts").innerHTML = S.alerts.length
    ? S.alerts.map((a) => `<li class="${a.level}">${esc(a.text
        ? (lang === "fr" && a.text_fr ? a.text_fr : a.text)
        : t(a.kind, label(a.denom)))}</li>`).join("")
    : `<li class="good">${t("allGood")}</li>`;

  const sc = S.session.scale;
  if (sc && sc.enabled) {
    const stLabel = t("scaleStates")[sc.status] || sc.status;
    $("scaleInfo").textContent = t("scaleStatus", sc.measured_g, sc.expected_g, stLabel, sc.overrides);
    $("approveScale").disabled = !sc.locked || Boolean(sc.fault);
    $("tareScale").disabled = Boolean(sc.fault);
  } else {
    $("scaleInfo").textContent = t("scaleOff");
    $("approveScale").disabled = true;
    $("tareScale").disabled = true;
  }

  $("cashbox").innerHTML = inv.cashbox.length
    ? `<div class="inserted" style="justify-content:flex-start">${inv.cashbox.map((c) => `${piece(c.denom)} <span class="num">x ${c.count}</span>`).join("&nbsp;&nbsp;")}</div>
       <p class="muted">${t("boxPieces", inv.cashbox_pieces, inv.cashbox_capacity)}</p>`
    : `<p class="muted">${t("boxEmpty")}</p>`;

  $("log").innerHTML = S.events.map((e) => `<li><time>${new Date(e.ts * 1000).toLocaleTimeString()}</time><span class="${e.level}">${esc(lang === "fr" && e.text_fr ? e.text_fr : e.text)}</span></li>`).join("");
  $("clear").disabled = !S.alerts.some((a) => a.kind === "fault");
  $("logStatus").textContent = S.log.ok ? t("logOk", S.log.records) : t("logBad", S.log.why);
}

$("float").onclick = () => act("/api/op/float");
$("empty").onclick = () => confirm(t("confirmEmpty")) && act("/api/op/empty-cashbox");
$("clear").onclick = () => act("/api/op/clear-fault");
$("approveScale").onclick = () => act("/api/op/scale/approve");
$("tareScale").onclick = () => act("/api/op/scale/tare");

applyLang();
api("/api/op/check").then(startFeed).catch(() => askPin());
