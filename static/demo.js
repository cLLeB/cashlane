// CashLane 3D demonstration.
// A 3D model of the self checkout, built from CSS 3D boxes, wired to the
// real lane: every button here makes the real lane do it, and every change
// of the lane is shown on the machine and explained in the side panel.
import { api, connect, esc, fmt as fmtEn, label, piece } from "./common.js";
import { printReceipt } from "./print.js";

const $ = (id) => document.getElementById(id);
const stage = $("stage");
const world = $("world");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------ language
let lang = "fr";
const fmt = (c) => lang === "fr"
  ? (c < 0 ? "-" : "") + Math.floor(Math.abs(c) / 100) + "," + String(Math.abs(c) % 100).padStart(2, "0") + " €"
  : fmtEn(c);
const pick = (en, fr) => (lang === "fr" && fr ? fr : en);

const L = {
  fr: {
    switchTo: "English", title3d: "démonstration 3D", openKiosk: "Écran client", openStaff: "Écran du personnel",
    viewAngle: "Vue 3/4", viewFront: "Face", viewSide: "Côté", viewInside: "Voir l'intérieur",
    dragHint: "Faites glisser pour tourner autour de la machine, molette pour zoomer.",
    tourTitle: "Visite guidée", tourPlay: "Lancer la visite", tourPause: "Pause", tourResume: "Reprendre",
    tourNext: "Étape suivante", tourStop: "Arrêter",
    basketTitle: "Panier", payCash: "Payer en espèces", payCard: "Payer par carte", cancel: "Annuler", newSale: "Client suivant",
    walletTitle: "Porte-monnaie (cliquez pour insérer)", fakeNote: "Faux billet de 20 €", useVoucher: "Utiliser le dernier bon",
    problemsTitle: "Pannes et cas particuliers", jam: "Bloquer le prochain rendu", jamOn: "Le prochain rendu va se bloquer",
    declineOff: "Carte suivante : acceptée", declineOn: "Carte suivante : refusée",
    paperOn: "Papier : chargé", paperOff: "Papier : vide", staffFix: "Le personnel débloque",
    insideTitle: "Dans la machine (journal en direct)", printReceipt: "Imprimer sur cet ordinateur", close: "Fermer",
    labNotes: "Billets", labCoins: "Pièces", labReceipt: "Ticket", labChange: "Monnaie", labCard: "Carte", labScan: "Scanner",
    cashbox: "Coffre", noteValidator: "Lecteur de billets", coinValidator: "Monnayeur",
    sScan: "Scannez vos articles", sCash: "Reste à payer", sCard: "Suivez le terminal", sPaying: "Rendu de la monnaie",
    sDone: "Merci !", sTotal: "Total", sIn: "Inséré", sCanTake: "Accepté maintenant", sEmpty: "Panier vide",
    tCard: "CARTE", tWait: "Présentez la carte", tOk: "ACCEPTÉ", tNo: "REFUSÉ",
    step: (n, m) => `Étape ${n} sur ${m}`, tourDone: "Visite terminée",
  },
  en: {
    switchTo: "Français", title3d: "3D demonstration", openKiosk: "Customer screen", openStaff: "Staff screen",
    viewAngle: "3/4 view", viewFront: "Front", viewSide: "Side", viewInside: "See inside",
    dragHint: "Drag to turn around the machine, scroll to zoom.",
    tourTitle: "Guided tour", tourPlay: "Start the tour", tourPause: "Pause", tourResume: "Resume",
    tourNext: "Next step", tourStop: "Stop",
    basketTitle: "Basket", payCash: "Pay with cash", payCard: "Pay by card", cancel: "Cancel", newSale: "Next customer",
    walletTitle: "Wallet (click to insert)", fakeNote: "Fake €20 note", useVoucher: "Use the last voucher",
    problemsTitle: "Faults and special cases", jam: "Jam the next payout", jamOn: "Next payout will jam",
    declineOff: "Next card: approve", declineOn: "Next card: decline",
    paperOn: "Paper: loaded", paperOff: "Paper: out", staffFix: "Staff clear the fault",
    insideTitle: "Inside the machine (live log)", printReceipt: "Print on this computer", close: "Close",
    labNotes: "Notes", labCoins: "Coins", labReceipt: "Receipt", labChange: "Change", labCard: "Card", labScan: "Scanner",
    cashbox: "Cashbox", noteValidator: "Note validator", coinValidator: "Coin validator",
    sScan: "Scan your items", sCash: "Left to pay", sCard: "Follow the card reader", sPaying: "Paying your change",
    sDone: "Thank you!", sTotal: "Total", sIn: "Inserted", sCanTake: "Taken now", sEmpty: "Basket empty",
    tCard: "CARD", tWait: "Present card", tOk: "APPROVED", tNo: "DECLINED",
    step: (n, m) => `Step ${n} of ${m}`, tourDone: "Tour finished",
  },
};
const t = (k, ...a) => { const v = L[lang][k] ?? L.en[k] ?? k; return typeof v === "function" ? v(...a) : v; };

// What happens inside, step by step. Shown in the side panel as it happens.
const EXPLAIN = {
  welcome: {
    fr: ["Une caisse automatique qui accepte les espèces", "Tout ce que vous voyez ici pilote la vraie caisse CashLane : le même code que l'écran client, les mêmes règles, le même journal. Lancez la visite guidée, ou essayez directement avec les boutons."],
    en: ["A self checkout that takes cash", "Everything you see here drives the real CashLane lane: the same code as the customer screen, the same rules, the same log. Start the guided tour, or try it yourself with the buttons."],
  },
  scan: {
    fr: ["Scan d'un article", "Le scanner lit le code-barres. La caisse le cherche dans le catalogue, ajoute l'article au panier et recalcule le total. Le panier est enregistré à chaque changement pour survivre à une coupure."],
    en: ["Scanning an item", "The scanner reads the barcode. The lane looks it up in the catalogue, adds it to the basket and works out the total again. The basket is saved on every change so it survives a power cut."],
  },
  cash: {
    fr: ["Ouverture du paiement en espèces", "Avant toute insertion, la caisse calcule, à partir des pièces réellement présentes dans ses trémies, quels billets et pièces elle pourrait accepter en rendant la monnaie exacte. Elle envoie cette liste aux lecteurs, qui refusent le reste, et l'écran grise ce qui n'est pas accepté."],
    en: ["Cash payment opens", "Before anything goes in, the lane works out, from the coins really inside its hoppers, which notes and coins it could take and still pay exact change. It sends that list to the validators, which refuse the rest, and the screen greys out what is not taken."],
  },
  coin: {
    fr: ["Une pièce entre", "Le monnayeur reconnaît la pièce et la crédite. Le trieur l'envoie dans sa trémie, où elle pourra servir à rendre la monnaie. La liste des pièces acceptées est recalculée après chaque insertion."],
    en: ["A coin goes in", "The coin validator recognises the coin and credits it. The sorter sends it into its hopper, where it can be paid out as change later. The list of accepted pieces is worked out again after every insert."],
  },
  note: {
    fr: ["Un billet entre", "Le lecteur lit le billet et le garde en séquestre. Le pilote demande à la caisse : puis je rendre la monnaie sur ce billet ? Oui : l'interrogation suivante l'empile et il est crédité. Non : le billet est rendu au client avec la raison."],
    en: ["A note goes in", "The validator reads the note and holds it in escrow. The driver asks the lane: can I give change on this note? Yes: the next poll stacks it and it is credited. No: the note is handed back with the reason."],
  },
  covered: {
    fr: ["Montant couvert, calcul de la monnaie", "La caisse cherche la monnaie exacte avec le moins de pièces possible, à partir du stock réel. Elle retire ces pièces de ses comptes avant de les rendre, puis demande aux trémies de payer et vérifie ce qui est vraiment sorti."],
    en: ["Paid: working out the change", "The lane looks for exact change with the fewest coins, from the real stock. It takes those coins off its books before paying them, then tells the hoppers to pay and checks what really came out."],
  },
  change: {
    fr: ["La monnaie sort", "Chaque trémie rend son nombre de pièces et indique combien sont réellement sorties. La monnaie tombe dans le gobelet."],
    en: ["Change comes out", "Each hopper pays its count of coins and reports how many really came out. The change drops into the cup."],
  },
  receipt: {
    fr: ["Ticket et journal scellé", "Le ticket est construit en octets d'imprimante ESC/POS, dans la langue du client. La vente est ajoutée au journal scellé : chaque enregistrement porte l'empreinte du précédent, toute modification serait détectée. Cliquez sur le ticket pour le lire ou l'imprimer sur cet ordinateur."],
    en: ["Receipt and sealed log", "The receipt is built as ESC/POS printer bytes, in the customer's language. The sale is added to the sealed log: each record carries the fingerprint of the one before, so any change would be detected. Click the receipt to read it or print it on this computer."],
  },
  voucher: {
    fr: ["Panne pendant le rendu : un bon", "Une trémie s'est bloquée. Les pièces qui ne sont pas sorties sont remises dans les comptes, et le montant manquant devient un bon avec un QR code, valable à n'importe quelle caisse. Le client ne repart jamais lésé et n'attend personne."],
    en: ["A fault during payout: a voucher", "A hopper jammed. Coins that did not come out are put back on the books, and the missing amount becomes a voucher with a QR code, valid at any lane. The customer is never short changed and waits for nobody."],
  },
  jam: {
    fr: ["Rendu en panne", "Tant que le personnel n'a pas débloqué la trémie, la caisse n'accepte que l'argent qui ne demande aucune monnaie : les billets plus grands que le montant dû sont grisés et refusés."],
    en: ["Payout out of order", "Until staff clear the hopper, the lane only takes money that needs no change: notes larger than the amount due are greyed out and refused."],
  },
  refused: {
    fr: ["Billet ou pièce rendu", "La raison s'affiche au client. Si la caisse n'avait pas la monnaie, c'est la règle d'acceptation qui a joué : mieux vaut refuser à l'entrée que devoir rendre un billet après coup."],
    en: ["A piece handed back", "The reason is shown to the customer. If the lane had no change for it, that is the acceptance rule at work: better to refuse at the slot than to hand a note back afterwards."],
  },
  fixed: {
    fr: ["Le personnel a débloqué", "La panne est marquée comme traitée sur l'écran du personnel. La caisse accepte de nouveau tout ce sur quoi elle peut rendre la monnaie."],
    en: ["Staff cleared the fault", "The fault is marked as dealt with on the staff screen. The lane again takes everything it can give change for."],
  },
  card: {
    fr: ["Paiement par carte", "La caisse demande au terminal exactement ce qui reste à payer, que le client ait déjà mis des espèces ou non."],
    en: ["Card payment", "The lane asks the terminal for exactly what is left to pay, whether or not the customer already put cash in."],
  },
  declined: {
    fr: ["Carte refusée", "Rien n'est débité. Le client revient où il était, avec ses espèces déjà insérées, et peut réessayer ou payer autrement."],
    en: ["Card declined", "Nothing is charged. The customer goes back to where they were, with any cash already inserted, and can try again or pay another way."],
  },
  redeem: {
    fr: ["Utilisation d'un bon", "Le code du bon est scanné comme un article. Sa valeur est déduite du total. Un bon ne sert qu'une fois : il est marqué utilisé à la fin de la vente."],
    en: ["Using a voucher", "The voucher code is scanned like an item. Its value comes off the total. A voucher works once: it is marked used when the sale ends."],
  },
  cancel: {
    fr: ["Annulation et remboursement", "L'argent inséré est rendu sous forme de monnaie, avec les mêmes étapes que la monnaie normale. L'annulation est écrite dans le journal scellé."],
    en: ["Cancel and refund", "The money put in comes back as change, through the same steps as normal change. The cancellation is written to the sealed log."],
  },
  inside: {
    fr: ["L'intérieur de la machine", "Chaque tube est une trémie de rendu : sa hauteur suit le nombre réel de pièces. Une trémie basse est hachurée. Les gros billets et le trop plein vont au coffre, qui ne sert jamais à rendre la monnaie."],
    en: ["Inside the machine", "Each tube is a change hopper: its height follows the real number of coins. A low hopper is striped. Large notes and overflow go to the cashbox, which is never used for change."],
  },
  end: {
    fr: ["Fin de la visite", "Vous avez vu le paiement en espèces avec monnaie, la règle d'acceptation, le bon après un bourrage, l'utilisation du bon, les espèces combinées à la carte, la carte refusée et le ticket. Tout est rejouable avec les boutons."],
    en: ["End of the tour", "You saw cash with change, the acceptance rule, a voucher after a jam, using the voucher, cash combined with card, a declined card and the receipt. Everything can be replayed with the buttons."],
  },
};
function explain(key, extra = "") {
  const e = EXPLAIN[key]?.[lang];
  if (!e) return;
  $("explainTitle").textContent = e[0];
  $("explainText").textContent = e[1] + (extra ? " " + extra : "");
}

// ------------------------------------------------------------------ 3D helpers
const P = (x, y, z) => `translate3d(${x}px, ${-y}px, ${z}px)`;
function div(cls, parent = world, html = "") {
  const d = document.createElement("div");
  d.className = cls;
  if (html) d.innerHTML = html;
  parent.appendChild(d);
  return d;
}
function plane(parent, cls, w, h, x, y, z, rot = "", html = "") {
  const d = div(cls, parent, html);
  Object.assign(d.style, { width: w + "px", height: h + "px", left: -w / 2 + "px", top: -h / 2 + "px" });
  d.style.transform = P(x, y, z) + " " + rot;
  return d;
}
function box(parent, cls, { x, y, z, w, h, d }) {
  const g = div("obj " + cls, parent);
  g.style.transform = P(x, y, z);
  const faces = [
    ["front", w, h, `translateZ(${d / 2}px)`], ["back", w, h, `rotateY(180deg) translateZ(${d / 2}px)`],
    ["right", d, h, `rotateY(90deg) translateZ(${w / 2}px)`], ["left", d, h, `rotateY(-90deg) translateZ(${w / 2}px)`],
    ["top", w, d, `rotateX(90deg) translateZ(${h / 2}px)`], ["bottom", w, d, `rotateX(-90deg) translateZ(${h / 2}px)`],
  ];
  for (const [name, fw, fh, tr] of faces) {
    const f = div("face " + name, g);
    Object.assign(f.style, { width: fw + "px", height: fh + "px", left: -fw / 2 + "px", top: -fh / 2 + "px", transform: tr });
  }
  return g;
}

// Where things are, in machine coordinates (y up, z towards the viewer).
const FRONT = 151;
const POS = {
  wallet: { x: 380, y: 560, z: 360 }, noteSlot: { x: 110, y: 500, z: FRONT + 6 }, noteIn: { x: 110, y: 500, z: 40 },
  coinSlot: { x: 110, y: 425, z: FRONT + 6 }, coinIn: { x: 110, y: 425, z: 40 },
  cardStart: { x: 420, y: 720, z: 340 }, terminal: { x: 140, y: 650, z: 150 },
  chute: { x: 0, y: 215, z: 120 }, cup: { x: 0, y: 128, z: FRONT + 12 },
  scanStart: { x: -380, y: 640, z: 220 }, glass: { x: -70, y: 600, z: 50 }, scanEnd: { x: -260, y: 660, z: -60 },
  printer: { x: -110, y: 500, z: FRONT + 1 },
};

// ------------------------------------------------------------------ the machine
const parts = {};
function buildMachine() {
  plane(world, "floor", 1600, 1600, 0, 0, 0, "rotateX(90deg)");
  box(world, "shell", { x: 0, y: 280, z: 0, w: 380, h: 560, d: 300 });              // cabinet
  box(world, "deck", { x: 0, y: 568, z: 20, w: 420, h: 16, d: 360 });              // counter
  box(world, "shell", { x: 0, y: 812, z: -130, w: 380, h: 470, d: 50 });           // screen column
  parts.screen = plane(world, "screen3d", 330, 240, 0, 850, -104);

  // scanner glass in the counter
  parts.glass = plane(world, "fit glass", 170, 120, POS.glass.x, 577, POS.glass.z, "rotateX(90deg)", '<div class="scanline"></div>');
  plane(world, "fit-label", 140, 16, POS.glass.x, 580, POS.glass.z + 80, "rotateX(90deg)").dataset.t = "labScan";

  // card terminal, leaning towards the customer
  const term = div("obj", world);
  term.style.transform = P(140, 612, 110) + " rotateX(-28deg)";
  box(term, "dark", { x: 0, y: 0, z: 0, w: 100, h: 70, d: 34 });
  parts.term = plane(term, "fit term-screen", 82, 52, 0, 0, 18, "");
  plane(world, "fit-label", 140, 16, 140, 560, FRONT + 40, "rotateX(90deg)").dataset.t = "labCard";

  // front panel fittings
  const fit = div("obj front-fittings", world);
  plane(fit, "fit slot-bezel", 130, 18, POS.printer.x, POS.printer.y, FRONT, "", '<i style="width:112px;height:5px"></i>');
  plane(fit, "fit-label", 140, 16, POS.printer.x, POS.printer.y + 26, FRONT).dataset.t = "labReceipt";
  plane(fit, "fit slot-bezel", 130, 44, POS.noteSlot.x, POS.noteSlot.y, FRONT, "", '<i style="width:108px;height:6px"></i>');
  plane(fit, "fit-label", 140, 16, POS.noteSlot.x, POS.noteSlot.y + 34, FRONT).dataset.t = "labNotes";
  plane(fit, "fit slot-bezel", 56, 56, POS.coinSlot.x, POS.coinSlot.y, FRONT, "", '<i style="width:8px;height:34px"></i>');
  plane(fit, "fit-label", 140, 16, POS.coinSlot.x, POS.coinSlot.y - 40, FRONT).dataset.t = "labCoins";
  plane(fit, "fit cup", 190, 96, 0, 140, FRONT);
  plane(fit, "fit-label", 140, 16, 0, 78, FRONT).dataset.t = "labChange";

  // receipt paper hanging from the printer slot
  parts.paper = div("paper", world);
  parts.paper.style.left = "-52px";
  parts.paper.style.transform = P(POS.printer.x, POS.printer.y - 4, FRONT + 3);
  parts.paper.onclick = openReceipt;

  // inside parts (shown in the inside view)
  parts.inner = div("obj inner", world);
  box(parts.inner, "dark", { x: 110, y: 500, z: 50, w: 120, h: 56, d: 150 });
  plane(parts.inner, "tube-label", 120, 14, 110, 545, 50, "").dataset.t = "noteValidator";
  box(parts.inner, "dark", { x: 110, y: 420, z: 60, w: 60, h: 60, d: 110 });
  plane(parts.inner, "tube-label", 120, 14, 110, 462, 60, "").dataset.t = "coinValidator";
  parts.cashbox = plane(parts.inner, "fit cashbox-face", 120, 110, -120, 420, 20);
  parts.tubes = div("obj", parts.inner);
}

function fitWorld() {
  const h = stage.clientHeight, w = stage.clientWidth;
  const s = Math.min(h / 1320, w / 980);
  world.style.top = "90%";
  world.dataset.scale = s;
  applyCamera();
}

// ------------------------------------------------------------------ camera
const cam = { rx: -14, ry: -30, zoom: 0 };
const VIEWS = { angle: [-14, -30], front: [-8, 0], side: [-10, -72], inside: [-16, -22] };
function applyCamera(animate = false) {
  world.style.transition = animate ? "transform .9s ease" : "none";
  const s = world.dataset.scale || 0.6;
  world.style.transform = `scale(${s}) translateZ(${cam.zoom}px) rotateX(${cam.rx}deg) rotateY(${cam.ry}deg)`;
}
function setView(name) {
  const [rx, ry] = VIEWS[name];
  Object.assign(cam, { rx, ry });
  setInside(name === "inside");
  applyCamera(true);
}
function setInside(on) {
  world.classList.toggle("inside", on);
  $("insideBtn").classList.toggle("on", on);
  if (on) explain("inside");
}
let drag = null;
stage.addEventListener("pointerdown", (e) => {
  if (e.target.closest("button") || e.target.closest(".paper")) return;
  drag = { x: e.clientX, y: e.clientY, rx: cam.rx, ry: cam.ry };
  stage.classList.add("dragging");
  stage.setPointerCapture(e.pointerId);
});
stage.addEventListener("pointermove", (e) => {
  if (!drag) return;
  cam.ry = drag.ry + (e.clientX - drag.x) * 0.35;
  cam.rx = Math.max(-50, Math.min(8, drag.rx - (e.clientY - drag.y) * 0.25));
  applyCamera();
});
stage.addEventListener("pointerup", () => { drag = null; stage.classList.remove("dragging"); });
stage.addEventListener("wheel", (e) => {
  e.preventDefault();
  cam.zoom = Math.max(-900, Math.min(600, cam.zoom - e.deltaY * 0.8));
  applyCamera();
}, { passive: false });
document.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => {
  if (b.dataset.view === "inside" && world.classList.contains("inside")) setView("angle");
  else setView(b.dataset.view);
}));

// ------------------------------------------------------------------ animation
let speed = 1;
async function fly(html, from, to, ms, { via = null, keep = false, easing = "ease-in-out", fade = false } = {}) {
  const f = div("flyer", world);
  const inner = div("", f, html);
  inner.style.transform = "translate(-50%, -50%)";
  inner.style.position = "absolute";
  const frames = [{ transform: P(from.x, from.y, from.z), opacity: 1 }];
  if (via) frames.push({ transform: P(via.x, via.y, via.z), opacity: 1, offset: 0.55 });
  frames.push({ transform: P(to.x, to.y, to.z), opacity: fade ? 0 : 1 });
  // Browsers pause animations in hidden tabs; the timer keeps the lane and
  // the tour moving even if nobody is looking.
  await Promise.race([
    f.animate(frames, { duration: ms / speed, easing, fill: "forwards" }).finished,
    sleep(ms / speed + 400),
  ]);
  if (!keep) f.remove();
  return f;
}
const lift = (p, dy = 0, dz = 0, dx = 0) => ({ x: p.x + dx, y: p.y + dy, z: p.z + dz });

async function animInsert(denom) {
  const note = denom >= 500;
  const slot = note ? POS.noteSlot : POS.coinSlot;
  await fly(piece(denom), POS.wallet, lift(slot, 0, 40), 700, { via: lift(slot, 60, 140, 80) });
  await fly(piece(denom), lift(slot, 0, 40), note ? POS.noteIn : POS.coinIn, 450, { fade: true, easing: "ease-in" });
}
async function animReturn(denom) {
  const note = denom >= 500;
  const slot = note ? POS.noteSlot : POS.coinSlot;
  await fly(piece(denom ?? 2000), note ? POS.noteIn : POS.coinIn, lift(slot, 0, 60), 450);
  await fly(piece(denom ?? 2000), lift(slot, 0, 60), POS.wallet, 650, { via: lift(slot, 40, 160, 60) });
}
async function animScan(name) {
  const html = `<div class="product">${esc(name)}</div>`;
  await fly(html, POS.scanStart, lift(POS.glass, 40), 600);
  parts.glass.classList.add("flash");
  setTimeout(() => parts.glass.classList.remove("flash"), 120);
  await fly(html, lift(POS.glass, 40), POS.scanEnd, 500);
}
async function animCard(to = POS.terminal) {
  await fly('<div class="cardchip"></div>', POS.cardStart, lift(to, 0, 30), 700, { keep: false });
}
const cupPieces = [];
async function animChange(changeGiven) {
  const list = changeGiven.flatMap((c) => Array(c.count).fill(c.denom)).slice(0, 30);
  explain("change");
  await Promise.all(list.map(async (d, i) => {
    await sleep((i * 140) / speed);
    const jitter = (Math.random() - 0.5) * 110;
    const to = { x: POS.cup.x + jitter, y: POS.cup.y + Math.random() * 14, z: POS.cup.z + Math.random() * 10 };
    const f = await fly(piece(d), lift(POS.chute, 0, 0, jitter * 0.3), to, 520, { keep: true, easing: "cubic-bezier(.5,0,1,1)" });
    f.classList.add("cup-piece");
    f.style.pointerEvents = "auto";
    f.onclick = clearCup;
    cupPieces.push(f);
  }));
}
function clearCup() {
  while (cupPieces.length) cupPieces.pop().remove();
}

// ------------------------------------------------------------------ receipt
let receipt = null;
async function showReceipt() {
  try { receipt = await api("/api/sim/receipt"); } catch { return; }
  if (!receipt.text) return;
  parts.paper.textContent = receipt.text;
  parts.paper.style.height = "0px";
  void parts.paper.offsetHeight;
  parts.paper.style.transitionDuration = 1.6 / speed + "s";
  parts.paper.style.height = Math.min(300, 12 + receipt.text.split("\n").length * 5.4) + "px";
  explain(state?.session.voucher_out ? "voucher" : "receipt",
    state?.session.voucher_out ? `${lang === "fr" ? "Code du bon" : "Voucher code"} : ${state.session.voucher_out.code}.` : "");
}
function hideReceipt() { parts.paper.style.height = "0px"; }
async function openReceipt() {
  // Always the latest receipt, even if it printed a moment ago.
  try { receipt = await api("/api/sim/receipt"); } catch { /* keep what we had */ }
  if (!receipt?.text) return;
  $("receiptText").textContent = receipt.text;
  $("receiptQr").innerHTML = (receipt.qr || []).map((c) => `<img src="/api/qr.svg?code=${encodeURIComponent(c)}" alt="${esc(c)}">`).join("");
  $("receiptOverlay").hidden = false;
}
$("closeReceipt").onclick = () => ($("receiptOverlay").hidden = true);
$("printBtn").onclick = () => receipt && printReceipt(receipt.text, receipt.qr);

// ------------------------------------------------------------------ screens on the machine
function renderScreen() {
  const s = state.session;
  const items = s.items.map((i) => `${i.qty} × ${esc(pick(i.name, i.name_fr))}`).slice(-4).join("<br>");
  let html = "";
  if (s.state === "scanning") {
    html = `<div class="s-head">${t("sScan")}</div><div class="s-items">${items || t("sEmpty")}</div>
      <div class="s-row" style="margin-top:8px"><b>${t("sTotal")}</b><b>${fmt(s.vouchers_in.length ? s.remaining : s.total)}</b></div>`;
  } else if (s.state === "cash") {
    html = `<div>${t("sCash")}</div><div class="s-big">${fmt(s.remaining)}</div>
      <div class="s-row"><span>${t("sTotal")} ${fmt(s.total)}</span><span>${t("sIn")} ${fmt(s.cash_total)}</span></div>
      <div style="font-size:10px;margin-top:4px">${t("sCanTake")}</div>
      <div class="s-chips">${state.accepted_now.map((a) => piece(a.denom, a.ok ? "" : "off")).join("")}</div>`;
  } else if (s.state === "card") {
    html = `<div class="s-head">${t("sCard")}</div><div class="s-big">${fmt(s.remaining)}</div>`;
  } else if (s.state === "dispensing") {
    html = `<div class="s-head">${t("sPaying")}</div><div class="s-big">${fmt(s.change_due)}</div>`;
  } else if (s.state === "done") {
    const given = s.change_given.reduce((a, c) => a + c.denom * c.count, 0);
    html = `<div class="s-head">${t("sDone")}</div>
      ${given ? `<div class="s-row"><span>${t("labChange")}</span><b>${fmt(given)}</b></div>` : ""}
      ${s.voucher_out ? `<div class="s-row"><span>${pick("Voucher", "Bon")}</span><b>${fmt(s.voucher_out.amount)}</b></div>
        <div style="font-family:monospace;font-size:12px">${esc(s.voucher_out.code)}</div>` : ""}`;
  }
  if (state.message && Date.now() - msgSeenAt < 4000) {
    html += `<div class="s-msg">${esc(pick(state.message.text, state.message.text_fr))}</div>`;
  }
  parts.screen.innerHTML = html;
}
let termText = null;
function renderTerminal(text) {
  termText = text ?? termText;
  parts.term.textContent = termText ?? t("tCard");
}

// ------------------------------------------------------------------ inside
let insideData = null;
let insideTimer = null;
function refreshInside() {
  clearTimeout(insideTimer);
  insideTimer = setTimeout(async () => {
    try { insideData = await api("/api/sim/inside"); } catch { return; }
    renderInside();
    renderFeed();
  }, 120);
}
function renderInside() {
  const recs = insideData.recyclers;
  if (parts.tubes.childElementCount !== recs.length * 3) {
    parts.tubes.innerHTML = "";
    const gap = Math.min(34, 330 / recs.length);
    recs.forEach((r, i) => {
      const x = -((recs.length - 1) * gap) / 2 + i * gap;
      const tube = plane(parts.tubes, "tube", 28, 190, x, 205, -40, "", '<div class="fill"></div>');
      tube.dataset.denom = r.denom;
      plane(parts.tubes, "tube-label", 60, 14, x, 312, -40, "").textContent = label(r.denom);
      plane(parts.tubes, "tube-count", 60, 12, x, 98, -40, "").dataset.count = r.denom;
    });
  }
  const fault = insideData.fault || "";
  for (const r of recs) {
    const tube = parts.tubes.querySelector(`.tube[data-denom="${r.denom}"]`);
    tube.querySelector(".fill").style.height = Math.round((186 * r.count) / r.capacity) + "px";
    tube.classList.toggle("low", r.count < r.low);
    tube.classList.toggle("jam", fault.includes(" " + label(r.denom) + " "));
    parts.tubes.querySelector(`[data-count="${r.denom}"]`).textContent = r.count;
  }
  parts.cashbox.innerHTML = `${t("cashbox")}<br>${fmt(insideData.cashbox_value)}`;
}
function renderFeed() {
  if (!insideData) return;
  $("feed").innerHTML = insideData.events.map((e) =>
    `<li><time>${new Date(e.ts * 1000).toLocaleTimeString()}</time><span class="${e.level}">${esc(pick(e.text, e.text_fr))}</span></li>`).join("");
}

// ------------------------------------------------------------------ live state
let state = null;
let msgSeenAt = 0;
let lastMsgId = 0;
let pendingInsert = null;
let localScans = 0;
let localCard = false;
let lastVoucher = null;

function qtySum(s) { return s.items.reduce((a, i) => a + i.qty, 0); }

async function onState(S) {
  const prev = state;
  state = S;
  const s = S.session;
  const p = prev?.session;

  if (p && s.id !== p.id) {           // next customer
    clearCup();
    hideReceipt();
    renderTerminal(t("tCard"));
  }
  if (p && s.id === p.id) {
    if (qtySum(s) > qtySum(p)) {
      if (localScans > 0) localScans--;
      else animScan(pick(s.items.at(-1)?.name, s.items.at(-1)?.name_fr) || "?");
      explain("scan");
    }
    if (s.vouchers_in.length > p.vouchers_in.length) explain("redeem");
    if (s.state !== p.state) {
      if (s.state === "cash") explain("cash");
      if (s.state === "card") {
        explain("card");
        renderTerminal(t("tWait"));
        if (!localCard) animCard();
        localCard = false;
      }
      if (p.state === "card" && s.state !== "done") { renderTerminal(t("tNo")); explain("declined"); }
      if (p.state === "card" && s.state === "done") renderTerminal(t("tOk"));
      if (s.state === "dispensing") explain(s.cancelled ? "cancel" : "covered");
      if (s.state === "done") {
        if (s.change_given.length) await animChange(s.change_given);
        if (s.voucher_out) lastVoucher = s.voucher_out.code;
        setTimeout(showReceipt, 300 / speed);
      }
    }
    if (s.cash_in.length > p.cash_in.length) {
      const d = s.cash_in.at(-1);
      if (pendingInsert && pendingInsert.denom === d) pendingInsert = null;
      explain(d >= 500 ? "note" : "coin");
    }
  }
  if (S.message && S.message.id !== lastMsgId) {
    lastMsgId = S.message.id;
    msgSeenAt = Date.now();
    if (prev && ["warn", "error"].includes(S.message.level)) {
      if (pendingInsert) { const d = pendingInsert.denom; pendingInsert = null; animReturn(d); }
      if (S.message.level === "warn") explain("refused", pick(S.message.text, S.message.text_fr));
    }
  }
  if (prev && !prev.devices.dispenser_fault && S.devices.dispenser_fault) explain("jam");
  if (prev && prev.devices.dispenser_fault && !S.devices.dispenser_fault) explain("fixed");

  renderScreen();
  renderButtons();
  refreshInside();
}

// ------------------------------------------------------------------ actions
const act = (path, body) => api(path, body ?? {}).catch((e) => toast(pick(e.message, e.fr)));
function toast(text) {
  const el = $("toast");
  el.textContent = text;
  el.className = "show warn";
  clearTimeout(el._h);
  el._h = setTimeout(() => (el.className = ""), 3000);
}
async function doScan(code, name) {
  localScans++;
  await animScan(name);
  await act("/api/scan", { code });
  await act("/api/sim/scale/match");
}
async function doInsert(denom, fake = false) {
  await animInsert(denom);
  pendingInsert = { denom, at: Date.now() };
  await act("/api/sim/insert", { denom, fake });
  setTimeout(() => { if (pendingInsert && Date.now() - pendingInsert.at > 2400) pendingInsert = null; }, 2600);
}
async function doCard() {
  localCard = true;
  renderTerminal(t("tWait"));
  await animCard();
  await act("/api/pay/card");
}
async function doVoucher() {
  if (!lastVoucher) return;
  localScans++;
  await fly('<div class="product" style="width:40px;height:56px;background:#fff">QR</div>', POS.scanStart, lift(POS.glass, 40), 600);
  parts.glass.classList.add("flash");
  setTimeout(() => parts.glass.classList.remove("flash"), 120);
  await act("/api/scan", { code: lastVoucher });
}

let catalog = [];
const DEMO_PRODUCTS = ["2000000000015", "2000000000107", "2000000000091", "B01", "B02", "F02", "F01"];
function buildControls() {
  $("products").innerHTML = DEMO_PRODUCTS.map((c) => {
    const p = catalog.find((x) => (x.barcode || x.code) === c);
    return p ? `<button data-code="${c}">${esc(pick(p.name, p.name_fr))} · ${fmt(p.price)}</button>` : "";
  }).join("");
  $("products").querySelectorAll("button").forEach((b) => (b.onclick = () => {
    const p = catalog.find((x) => (x.barcode || x.code) === b.dataset.code);
    doScan(b.dataset.code, pick(p.name, p.name_fr));
  }));
  const wallet = [10000, 5000, 2000, 1000, 500, 200, 100, 50, 20, 10, 5, 2, 1];
  $("wallet").innerHTML = wallet.map((d) => `<button data-d="${d}" title="${label(d)}">${piece(d)}</button>`).join("");
  $("wallet").querySelectorAll("button").forEach((b) => (b.onclick = () => doInsert(Number(b.dataset.d))));
}
$("payCash").onclick = () => act("/api/pay/cash");
$("payCard").onclick = () => doCard();
$("cancelBtn").onclick = () => act(state?.session.state === "cash" && !state.session.cash_in.length ? "/api/back" : "/api/cancel");
$("newBtn").onclick = () => act("/api/new");
$("fakeBtn").onclick = () => doInsert(2000, true);
$("voucherBtn").onclick = () => doVoucher();
$("jamBtn").onclick = () => act("/api/sim/jam", { on: !state?.devices.dispenser_jam_next });
$("declineBtn").onclick = () => act("/api/sim/card", { on: state?.devices.card_mode !== "approve" });
let paper = true;
$("paperBtn").onclick = async () => { const r = await api("/api/sim/paper", { on: !paper }); paper = r.paper; renderButtons(); };
$("staffFixBtn").onclick = () => act("/api/sim/clear-fault");

function renderButtons() {
  if (!state) return;
  const s = state.session;
  $("payCash").disabled = !(s.state === "scanning" && s.items.length && s.remaining);
  $("payCard").disabled = !(["scanning", "cash"].includes(s.state) && s.items.length && s.remaining);
  $("newBtn").disabled = s.state !== "done";
  $("voucherBtn").disabled = !(lastVoucher && s.state === "scanning");
  $("jamBtn").classList.toggle("on", state.devices.dispenser_jam_next);
  $("jamBtn").textContent = state.devices.dispenser_jam_next ? t("jamOn") : t("jam");
  $("declineBtn").classList.toggle("on", state.devices.card_mode !== "approve");
  $("declineBtn").textContent = state.devices.card_mode === "approve" ? t("declineOff") : t("declineOn");
  $("paperBtn").classList.toggle("on", !paper);
  $("paperBtn").textContent = paper ? t("paperOn") : t("paperOff");
  $("staffFixBtn").disabled = !state.devices.dispenser_fault;
}

// ------------------------------------------------------------------ guided tour
const tour = { running: false, paused: false, skip: null, stop: false };
class TourStopped extends Error {}

function waitStep(ms) {
  return new Promise((resolve, reject) => {
    let left = ms / speed;
    const tick = 100;
    const timer = setInterval(() => {
      if (tour.stop) { clearInterval(timer); reject(new TourStopped()); return; }
      if (tour.skip) { tour.skip = null; clearInterval(timer); resolve(); return; }
      if (!tour.paused) left -= tick;
      if (left <= 0) { clearInterval(timer); resolve(); }
    }, tick);
  });
}
async function waitFor(cond, ms = 8000) {
  const end = Date.now() + ms;
  while (!cond()) {
    if (tour.stop) throw new TourStopped();
    if (Date.now() > end) return false;
    await sleep(80);
  }
  return true;
}
async function say(key, n, m, extra = "") {
  explain(key, extra);
  $("stepLabel").textContent = t("step", n, m);
  $("tourBar").style.width = Math.round((100 * n) / m) + "%";
  const e = EXPLAIN[key][lang];
  await waitStep(2600 + (e[0].length + e[1].length) * 38);
}
async function resetLane() {
  await act("/api/sim/jam", { on: false });
  await act("/api/sim/card", { on: true });
  await api("/api/sim/paper", { on: true }).then((r) => (paper = r.paper));
  if (state.devices.dispenser_fault || state.devices.scale_fault) await act("/api/sim/clear-fault");
  const st = state.session.state;
  if (st === "done") await act("/api/new");
  else if (st === "cash") await act(state.session.cash_in.length ? "/api/cancel" : "/api/back");
  await waitFor(() => ["scanning", "done"].includes(state.session.state));
  if (state.session.state === "done") await act("/api/new");
  await waitFor(() => state.session.state === "scanning");
  if (state.session.items.length || state.session.vouchers_in.length) await act("/api/cancel");
  await act("/api/sim/scale/clear");
  clearCup();
  hideReceipt();
}
const name = (code) => { const p = catalog.find((x) => (x.barcode || x.code) === code); return pick(p.name, p.name_fr); };

async function runTour() {
  const M = 12;
  setView("angle");
  await resetLane();
  await say("welcome", 1, M);

  // 1. scanning
  await doScan("2000000000015", name("2000000000015"));
  await sleep(300 / speed);
  await doScan("2000000000107", name("2000000000107"));
  await sleep(300 / speed);
  await doScan("B02", name("B02"));
  await say("scan", 2, M);

  // 2. cash opens, acceptance rule
  await act("/api/pay/cash");
  await waitFor(() => state.session.state === "cash");
  setView("front");
  await say("cash", 3, M);

  // 3. a coin, seen from inside
  setView("inside");
  await say("inside", 4, M);
  await doInsert(200);
  await waitFor(() => state.session.cash_in.length === 1);
  await say("coin", 5, M);
  setView("angle");

  // 4. a note, change, receipt
  await doInsert(1000);
  await waitFor(() => state.session.state === "done", 12000);
  await say("covered", 6, M);
  await waitFor(() => receipt && receipt.text, 4000);
  await say("receipt", 7, M);
  openReceipt();
  await waitStep(4500);
  $("receiptOverlay").hidden = true;

  // 5. a jam during payout becomes a voucher
  await act("/api/new");
  await waitFor(() => state.session.state === "scanning");
  await doScan("F01", name("F01"));
  await act("/api/sim/jam", { on: true });
  await act("/api/pay/cash");
  await waitFor(() => state.session.state === "cash");
  await doInsert(500);
  await waitFor(() => state.session.state === "done", 12000);
  await waitStep(1500);
  await say("voucher", 8, M, state.session.voucher_out ? `${lang === "fr" ? "Code" : "Code"} : ${state.session.voucher_out.code}.` : "");

  // 6. while the payout is broken, large notes are refused
  await act("/api/new");
  await waitFor(() => state.session.state === "scanning");
  await doScan("F02", name("F02"));
  await act("/api/pay/cash");
  await waitFor(() => state.session.state === "cash");
  await say("jam", 9, M);
  await doInsert(2000);
  await waitStep(2500);
  await act("/api/sim/clear-fault");
  await waitStep(1200);
  await doInsert(200);
  await waitFor(() => state.session.state === "done", 12000);
  await say("fixed", 10, M);

  // 7. the voucher, cash then card, a declined card
  await act("/api/new");
  await waitFor(() => state.session.state === "scanning");
  await doScan("2000000000091", name("2000000000091"));
  if (lastVoucher) { await doVoucher(); await waitStep(1200); }
  await say("redeem", 11, M);
  await act("/api/pay/cash");
  await waitFor(() => state.session.state === "cash");
  await doInsert(200);
  await waitFor(() => state.session.cash_in.length === 1);
  await act("/api/sim/card", { on: false });
  await doCard();
  // First see the card screen, then wait for the terminal's answer: checking
  // "back on cash?" straight away would pass before the payment even began.
  await waitFor(() => state.session.state === "card", 5000);
  await waitFor(() => state.session.state === "cash", 10000);
  await waitStep(2500);
  await act("/api/sim/card", { on: true });
  await doCard();
  await waitFor(() => state.session.state === "card", 5000);
  await waitFor(() => state.session.state === "done", 10000);
  await waitStep(2000);
  await say("end", 12, M);
}

$("tourPlay").onclick = async () => {
  if (tour.running) return;
  Object.assign(tour, { running: true, paused: false, stop: false, skip: null });
  setTourButtons();
  try {
    await runTour();
    $("stepLabel").textContent = t("tourDone");
  } catch (e) {
    if (!(e instanceof TourStopped)) { console.error(e); toast(String(e.message || e)); }
  }
  tour.running = false;
  setTourButtons();
};
$("tourPause").onclick = () => { tour.paused = !tour.paused; setTourButtons(); };
$("tourNext").onclick = () => { tour.skip = true; };
$("tourStop").onclick = () => { tour.stop = true; };
$("tourSpeed").onchange = (e) => { speed = Number(e.target.value); };
function setTourButtons() {
  $("tourPlay").disabled = tour.running;
  $("tourPause").disabled = !tour.running;
  $("tourNext").disabled = !tour.running;
  $("tourStop").disabled = !tour.running;
  $("tourPause").textContent = tour.paused ? t("tourResume") : t("tourPause");
}

// ------------------------------------------------------------------ language
function applyLang() {
  document.documentElement.lang = lang;
  document.title = lang === "fr" ? "CashLane · Démonstration 3D" : "CashLane · 3D demonstration";
  document.querySelectorAll("[data-t]").forEach((el) => (el.textContent = t(el.dataset.t)));
  $("langToggle").textContent = t("switchTo");
  setTourButtons();
  if (catalog.length) buildControls();
  if (state) { renderScreen(); renderButtons(); renderFeed(); if (insideData) renderInside(); }
  renderTerminal(t("tCard"));
}
$("langToggle").onclick = () => {
  lang = lang === "fr" ? "en" : "fr";
  applyLang();
  explain("welcome");
  act("/api/lang", { lang });
};

// ------------------------------------------------------------------ start
buildMachine();
fitWorld();
window.addEventListener("resize", fitWorld);
catalog = await api("/api/catalog");
applyLang();
explain("welcome");
api("/api/sim/receipt").then((r) => { paper = r.paper; receipt = r.text ? r : null; renderButtons(); });
connect(onState, (up) => $("link").classList.toggle("on", up));
