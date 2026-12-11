// kaliVigie : prototype. État, rendu, actions, clavier. Aucune dépendance.
import {
  chargerDonnees, casLimites, DOMAINES, DOMAINES_ORDRE, NIVEAUX_VEILLE,
} from "./donnees.js";
import {
  ligne, detail, etat, squelettes, reglages, domaineReglage, icone, esc,
} from "./vues.js";
import { activerGestes } from "./gestes.js";
import {
  filtresVides, cloner, egaux, statutDe, passeFiltres, nbActifs, basculer, retirer, sourcesDisponibles,
} from "./filtres.js";
import { panneauFiltres, zonePuces, vuesHtml } from "./vues-filtres.js";
import { monterRecherche } from "./recherche-ui.js";
import { monterMenuDemo } from "./demo.js";

const $ = (sel) => document.querySelector(sel);
const app = $("#app");
const panneau = $("#detail");
const toast = $("#toast");
const lateral = $("#lateral");
const coque = $("#coque");
// À partir de 1024 px, le détail est une colonne toujours visible, qui suit la sélection.
const large = matchMedia("(min-width: 1024px)");
const barre = $(".barre");
const menuVues = $("#menu-vues");
const LARGE_LATERAL = matchMedia("(min-width: 1280px)");

// ---------- Stockage (localStorage, tolérant à son absence) ----------
const stock = {
  lire(cle, defaut) { try { return JSON.parse(localStorage.getItem(`kv:${cle}`)) ?? defaut; } catch { return defaut; } },
  ecrire(cle, val) { try { localStorage.setItem(`kv:${cle}`, JSON.stringify(val)); } catch { /* stockage indisponible : on garde en mémoire */ } },
};

const params = new URLSearchParams(location.search);
const reglagesDefaut = () => Object.fromEntries(DOMAINES_ORDRE.map((id) => [id, { actif: true, niveau: "tout" }]));

export const etatApp = {
  data: null,
  vue: location.hash === "#reglages" || params.get("vue") === "reglages" ? "reglages" : "flux",
  onglet: params.get("onglet") === "plus-tard" ? "plus-tard" : "trier",
  domaine: params.get("domaine"),
  sel: null,
  detailId: null,
  ouverts: new Set([0]),
  etat: params.get("etat") ?? "normal",
  cas: params.get("cas") === "1",
  decisions: stock.lire("decisions", {}),
  votes: stock.lire("votes", {}),
  reglages: { ...reglagesDefaut(), ...stock.lire("reglages", {}) },
  prefs: { theme: params.get("theme") ?? stock.lire("theme", "auto"), police: params.get("police") ?? stock.lire("police", "schibsted") },
  astuceVue: stock.lire("astuce", false),
  urgentsDeplies: false,
  annuler: null,
  ordre: [],
  f: filtresVides(),
  tri: "importance",
  panneau: false,
  dets: new Set(),
  vues: null,
  renVue: null,
};
const E = etatApp;

const VUES_DEFAUT = [
  { id: "matin", nom: "Mon matin", f: { ouUC: true, periode: "visite" }, domaine: null, tri: "importance" },
  { id: "geo-fiable", nom: "Géopolitique fiable", f: { fiab: ["verte"] }, domaine: "geopolitique", tri: "importance" },
];
E.vues = stock.lire("vues", null) ?? VUES_DEFAUT.map((v) => ({ ...v, f: cloner(v.f) }));

/** `?f=fiab.verte,urgent,periode.7j,panneau` : filtres posés par l'URL (captures, démonstration). */
function filtresDepuisUrl(texte) {
  const f = filtresVides();
  for (const jeton of (texte ?? "").split(",").filter(Boolean)) {
    const [cle, val] = jeton.split(".");
    if (cle === "panneau") E.panneau = true;
    else basculer(f, cle, val ?? "");
  }
  return f;
}
if (params.get("f")) E.f = filtresDepuisUrl(params.get("f"));
if (params.get("tri") === "recent") E.tri = "recent";

// ---------- Sélection des sujets visibles ----------
const tousLesSujets = () => (E.cas ? [...casLimites(E.data.sujets, E.data.derniereVisite), ...E.data.sujets] : E.data.sujets);

function passeReglages(s) {
  return s.domaines.some((d) => {
    const r = E.reglages[d];
    return r?.actif && s.importance >= NIVEAUX_VEILLE[r.niveau].seuil;
  });
}
const ctxTemps = () => ({ maintenant: E.data.maintenant, derniereVisite: E.data.derniereVisite });
/** Un filtre de statut remplace la distinction À trier / Plus tard : on peut ainsi relire ce qui est lu ou masqué. */
function dansOnglet(s, onglet, f) {
  const st = statutDe(E.decisions[s.id]);
  if (f.statut.length) return f.statut.includes(st);
  return onglet === "plus-tard" ? st === "plus_tard" : st === "non-lu";
}

function sujetsVisibles(onglet = E.onglet, domaine = E.domaine, f = E.f) {
  const ctx = ctxTemps();
  return tousLesSujets().filter((s) => passeReglages(s) && dansOnglet(s, onglet, f) && (!domaine || s.domaines.includes(domaine)) && passeFiltres(s, f, ctx));
}

function groupes(liste) {
  const parImportance = (a, b) => b.importance - a.importance || b.t - a.t;
  const urgents = E.onglet === "trier" || E.f.statut.length ? liste.filter((s) => s.urgent).sort(parImportance) : [];
  const reste = liste.filter((s) => !urgents.includes(s));
  const nouveaux = reste.filter((s) => s.nouveau).sort(parImportance);
  const vus = reste.filter((s) => !s.nouveau).sort((a, b) => b.t - a.t);
  return { urgents, nouveaux, vus };
}
const URGENTS_VISIBLES = 4;

// ---------- Rendu ----------
const domainesActifs = () => DOMAINES_ORDRE.filter((id) => E.reglages[id].actif && E.data.packs.some((p) => p.id === id));

const nomDomaine = (id) => DOMAINES[id]?.court ?? id;

function baseCompteurs() {
  const demoVide = E.etat === "vide" || E.etat === "tout-trie";
  const base = demoVide ? [] : tousLesSujets().filter((s) => passeReglages(s));
  return {
    base,
    nbTrier: base.filter((s) => !E.decisions[s.id]).length,
    nbPlus: base.filter((s) => E.decisions[s.id] === "plus_tard").length,
  };
}

function renderFiltres(total) {
  const { base, nbTrier, nbPlus } = baseCompteurs();
  const chips = domainesActifs().map((id, i) => {
    const n = base.filter((s) => !E.decisions[s.id] && s.domaines.includes(id)).length;
    return `<button class="puce" aria-pressed="${E.domaine === id}" data-act="domaine" data-pack="${id}">${DOMAINES[id].court} <span class="nb">${n}</span><span class="touche">${i + 1}</span></button>`;
  }).join("");
  const onglet = (cle, nom, n) => `<button class="onglet" role="tab" aria-selected="${E.onglet === cle && !E.f.statut.length}" data-act="onglet" data-onglet="${cle}">${nom} <span class="nb">${n}</span></button>`;
  const actifs = nbActifs(E.f);
  const tri = (cle, nom) => `<button data-act="tri" data-tri="${cle}" aria-pressed="${E.tri === cle}">${nom}</button>`;
  const puces = zonePuces(E.f, total, E.domaine, E.domaine && nomDomaine(E.domaine));
  const panneauHtml = E.panneau ? panneauFiltres(E.f, sourcesDisponibles(tousLesSujets()), total, E.dets) : "";
  return `<div class="filtres"><div class="page filtres-in">
      <div class="rangee-onglets"><div class="onglets" role="tablist" aria-label="Vue">${onglet("trier", "À trier", nbTrier)}${onglet("plus-tard", "Plus tard", nbPlus)}</div>
        <button class="btn-vues" data-act="menu-vues" aria-haspopup="true">${icone("vues", "icone-s")}Vues</button></div>
      <div class="domaines" role="group" aria-label="Filtrer par domaine">
        <button class="puce" aria-pressed="${!E.domaine}" data-act="domaine" data-pack="">Tous <span class="nb">${nbTrier}</span><span class="touche">0</span></button>${chips}
      </div>
      <div class="rangee-outils">
        <button class="btn-filtres" data-act="filtres-ouvrir" aria-expanded="${E.panneau}" aria-controls="panneau">${icone("filtres", "icone-s")}Filtres${actifs ? ` <span class="badge">${actifs}</span>` : ""}<span class="touche">f</span></button>
        ${puces ? "" : `<span class="compte" role="status">${total} ${total > 1 ? "sujets" : "sujet"}</span>`}
        <div class="tri" role="group" aria-label="Trier par">${tri("importance", "Importance")}${tri("recent", "Plus récent")}</div>
      </div>
      ${puces}
    </div></div>
    ${panneauHtml}
    <div class="page astuce" ${E.astuceVue ? "hidden" : ""}><span>Glisse une ligne vers la droite pour « Lu », vers la gauche pour « Plus tard ».</span><button data-act="astuce-ok">Compris</button></div>`;
}

function sectionsListe(liste) {
  const { urgents, nouveaux, vus } = groupes(liste);
  const montres = E.urgentsDeplies ? urgents : urgents.slice(0, URGENTS_VISIBLES);
  const cachees = urgents.length - montres.length;
  const titre = (cls, nom, n, extra = "") => `<h2 class="groupe-titre ${cls}">${nom} <span class="nb">${n}</span>${extra ? `<span class="gt-info">${extra}</span>` : ""}</h2>`;
  const depart = `hier, ${new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" }).format(E.data.derniereVisite)}`;
  const o = { maintenant: E.data.maintenant, onglet: E.onglet };
  const rows = (l, plus = {}) => l.map((s) => ligne(s, { ...o, ...plus, selectionnee: s.id === E.sel })).join("");
  if (E.tri === "recent") {
    const tous = [...liste].sort((a, b) => b.t - a.t);
    E.ordre = tous.map((s) => s.id);
    return { html: `<section>${titre("", "Du plus récent au plus ancien", tous.length)}<ol>${rows(tous, { marqueUrgent: true })}</ol></section>`, tous };
  }
  E.ordre = [...montres, ...nouveaux, ...vus].map((s) => s.id);
  let html = "";
  if (urgents.length) {
    html += `<section>${titre("urgent", `${icone("drapeau", "drapeau")}Urgents`, urgents.length, "Les plus importants d'abord")}<ol>${rows(montres)}</ol>`;
    if (cachees > 0) html += `<button class="voir-plus" data-act="deplier-urgents">${icone("bas", "icone-s")}Voir les ${cachees} autres urgents</button>`;
    html += "</section>";
  }
  if (nouveaux.length) html += `<section>${titre("", "Nouveau depuis ta dernière visite", nouveaux.length, depart)}<ol>${rows(nouveaux)}</ol></section>`;
  if (vus.length) html += `<section>${titre("vu", "Déjà vus", vus.length)}<ol>${rows(vus)}</ol></section>`;
  return { html };
}

function renderListe(liste) {
  E.ordre = [];
  sectionsListe(liste);
  if (!E.ordre.includes(E.sel)) E.sel = E.ordre[0] ?? null;
  // Deuxième passe : la sélection a pu changer, la bonne ligne doit être marquée.
  return `<div class="page">${sectionsListe(liste).html}</div>`;
}

function renderLateral() {
  const { base, nbTrier, nbPlus } = baseCompteurs();
  const surFlux = E.vue === "flux";
  const item = (attrs, actif, nom, n, touche = "") => `<button class="lat-item" ${attrs} aria-pressed="${actif}">${nom}<span class="lat-fin"><span class="nb">${n}</span>${touche === "" ? "" : `<span class="touche">${touche}</span>`}</span></button>`;
  const doms = domainesActifs().map((id, i) => item(`data-act="domaine" data-pack="${id}"`, surFlux && E.domaine === id, DOMAINES[id].court, base.filter((s) => !E.decisions[s.id] && s.domaines.includes(id)).length, i + 1)).join("");
  return `<div class="lat-groupe">
      ${item('data-act="onglet" data-onglet="trier"', surFlux && E.onglet === "trier" && !E.domaine && !E.f.statut.length, "À trier", nbTrier, 0)}
      ${item('data-act="onglet" data-onglet="plus-tard"', surFlux && E.onglet === "plus-tard" && !E.f.statut.length, "Plus tard", nbPlus)}
    </div>
    <div class="lat-groupe"><p class="lat-titre">Domaines</p>${doms}</div>
    <div class="lat-groupe"><p class="lat-titre">Vues</p>${htmlVues()}</div>
    <div class="lat-groupe lat-bas"><button class="lat-item" data-act="vers-reglages" aria-pressed="${!surFlux}">Réglages</button></div>`;
}

function vueActuelleId() {
  if (E.vue !== "flux") return null;
  return E.vues.find((v) => egaux(v.f, E.f) && (v.domaine ?? null) === (E.domaine ?? null))?.id ?? null;
}

function htmlVues() {
  const comptes = Object.fromEntries(E.vues.map((v) => [v.id, sujetsVisibles("trier", v.domaine ?? null, cloner(v.f)).length]));
  return vuesHtml(E.vues, { actuelle: vueActuelleId(), renommer: E.renVue, comptes });
}

function cleEtatVide() {
  if (E.etat === "vide" || E.etat === "tout-trie") return E.etat;
  if (nbActifs(E.f) || E.domaine) return "aucun";
  if (E.onglet === "plus-tard") return "plus-tard-vide";
  return Object.keys(E.decisions).length ? "tout-trie" : "vide";
}

const actionsEtat = () => {
  const nPlus = sujetsVisibles("plus-tard", null, filtresVides()).length;
  const voirPlus = nPlus ? [{ act: "onglet-plus-tard", libelle: `Voir Plus tard (${nPlus})`, principal: true }] : [];
  const regler = { act: "vers-reglages", libelle: "Régler les domaines" };
  return {
    vide: [...voirPlus, regler], "tout-trie": [...voirPlus, regler], erreur: [{ act: "reessayer", libelle: "Réessayer", principal: true }],
    "plus-tard-vide": [{ act: "onglet-trier", libelle: "Retour aux sujets à trier", principal: true }],
    aucun: [{ act: "filtres-effacer-tout", libelle: "Tout effacer", principal: true }],
  };
};

function renderFlux() {
  E.ordre = [];
  if (E.etat === "chargement" || !E.data) return `<div class="page">${squelettes()}</div>`;
  if (E.etat === "erreur") return `<div class="page">${etat("erreur", actionsEtat())}</div>`;
  if (E.etat === "premier") return reglages(E.data.packs, E.reglages, true);
  const demo = E.etat === "vide" || E.etat === "tout-trie";
  const liste = demo ? [] : sujetsVisibles();
  const corps = liste.length ? renderListe(liste) : `<div class="page">${etat(cleEtatVide(), actionsEtat())}</div>`;
  return renderFiltres(liste.length) + corps;
}

/** Mémorise défilement, focus et listes ouvertes pour que le panneau de filtres ne « saute » pas à chaque clic. */
function instantane() {
  const a = document.activeElement;
  const cible = a && (app.contains(a) || lateral.contains(a)) ? { ...a.dataset, classe: a.className } : null;
  const defile = Object.fromEntries([...app.querySelectorAll(".pf-liste")].map((d) => [d.dataset.det, d.querySelector(".pf-defile")?.scrollTop ?? 0]));
  return { haut: app.scrollTop, fenetre: scrollY, cible, defile };
}

function restaurer(m) {
  app.scrollTop = m.haut;
  scrollTo({ top: m.fenetre });
  for (const [det, y] of Object.entries(m.defile)) {
    const d = app.querySelector(`.pf-liste[data-det="${det}"] .pf-defile`);
    if (d) d.scrollTop = y;
  }
  const c = m.cible;
  if (!c?.act) return;
  const attrs = ["act", "cle", "val", "pack", "onglet", "tri"].filter((k) => c[k] !== undefined).map((k) => `[data-${k}="${CSS.escape(c[k])}"]`).join("");
  document.querySelector(`#app ${attrs}, #lateral ${attrs}`)?.focus({ preventScroll: true });
}

function ajusterCoque() {
  const surReglages = E.vue === "reglages" && E.data;
  lateral.innerHTML = E.data && E.etat !== "premier" ? renderLateral() : "";
  menuVues.innerHTML = E.data ? htmlVues() : "";
  const sans = surReglages || !E.data || E.etat !== "normal" || !E.ordre.length;
  coque.classList.toggle("sans-detail", sans);
  coque.classList.toggle("sans-lateral", !E.data || E.etat === "premier");
  if (sans) { fermerDetail(false); return; }
  if (large.matches) E.detailId = E.sel;
  renderDetail();
}

export function render({ garder = false } = {}) {
  const mem = garder ? instantane() : null;
  document.documentElement.dataset.police = E.prefs.police;
  document.body.classList.toggle("panneau-ouvert", E.panneau && E.vue === "flux");
  if (E.prefs.theme === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = E.prefs.theme;
  document.querySelectorAll(".nav-lien").forEach((a) => (a.dataset.vue === E.vue ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  const surReglages = E.vue === "reglages" && E.data;
  app.innerHTML = surReglages ? reglages(E.data.packs, E.reglages, false) : renderFlux();
  ajusterCoque();
  if (mem) restaurer(mem);
  if (E.renVue) [...document.querySelectorAll(".vue-nom")].find((i) => i.offsetParent)?.select();
}

function renderDetail() {
  const s = tousLesSujets().find((x) => x.id === E.detailId);
  const ouvert = Boolean(s);
  document.body.classList.toggle("detail-ouvert", ouvert);
  panneau.classList.toggle("ouvert", ouvert);
  if (!ouvert) { panneau.innerHTML = large.matches ? '<p class="detail-vide">Sélectionne un sujet pour le lire ici.</p>' : ""; return; }
  const i = E.ordre.indexOf(s.id);
  const position = i >= 0 ? `${i + 1} sur ${E.ordre.length}` : "";
  panneau.innerHTML = detail(s, { maintenant: E.data.maintenant, onglet: E.onglet, ouverts: E.ouverts, position });
}

// ---------- Navigation et sélection ----------
function selectionner(id, { focus = true } = {}) {
  if (id == null) return;
  E.sel = id;
  app.querySelectorAll(".ligne").forEach((li) => {
    const est = Number(li.dataset.id) === id;
    li.classList.toggle("selectionnee", est);
    li.tabIndex = est ? 0 : -1;
    if (est && focus) { li.focus({ preventScroll: true }); li.scrollIntoView({ block: "nearest" }); }
  });
  if (E.detailId != null) { E.detailId = id; E.ouverts = new Set([0]); renderDetail(); panneau.scrollTop = 0; }
}

function deplacer(delta) {
  if (!E.ordre.length) return;
  const i = E.ordre.indexOf(E.sel);
  const cible = E.ordre[Math.min(E.ordre.length - 1, Math.max(0, (i < 0 ? -1 : i) + delta))];
  selectionner(cible);
}

function ouvrirDetail(id) {
  E.detailId = id;
  E.sel = id;
  E.ouverts = new Set([0]);
  selectionner(id, { focus: false });
  renderDetail();
  panneau.scrollTop = 0;
  panneau.querySelector("#detail-titre")?.focus({ preventScroll: true });
}

function fermerDetail(rendreFocus = true) {
  if (E.detailId == null && !panneau.classList.contains("ouvert")) return;
  E.detailId = null;
  document.body.classList.remove("detail-ouvert");
  panneau.classList.remove("ouvert");
  if (rendreFocus) app.querySelector(".ligne.selectionnee")?.focus({ preventScroll: true });
}

// ---------- Décisions de tri ----------
const MESSAGES = {
  lu: "Marqué comme lu.",
  plus_tard: "Mis de côté pour plus tard.",
  retour: "Remis dans les sujets à trier.",
  pas_interesse: "Masqué. Ce type de sujet remontera moins.",
};
let minuteurToast = 0;

function afficherToast(message, annulable) {
  clearTimeout(minuteurToast);
  toast.innerHTML = `<p>${esc(message)}</p>${annulable ? '<button data-act="annuler">Annuler <span class="sr">(touche u)</span></button>' : ""}`;
  toast.classList.add("visible");
  minuteurToast = setTimeout(() => { toast.classList.remove("visible"); E.annuler = null; }, 7000);
}

function decider(type, id = E.sel) {
  if (id == null) return;
  const dansPlusTard = E.onglet === "plus-tard";
  const effectif = dansPlusTard && type === "plus_tard" ? "retour" : type;
  const avant = { decision: E.decisions[id], vote: E.votes[id] };
  const i = E.ordre.indexOf(id);
  const suivant = E.ordre[i + 1] ?? E.ordre[i - 1] ?? null;
  if (effectif === "retour") delete E.decisions[id]; else E.decisions[id] = type;
  if (type === "pas_interesse") E.votes[id] = -1;
  stock.ecrire("decisions", E.decisions);
  stock.ecrire("votes", E.votes);
  E.annuler = { id, avant };
  const detailOuvert = E.detailId != null;
  E.sel = suivant;
  if (detailOuvert) E.detailId = suivant;
  render();
  if (E.sel != null) selectionner(E.sel, { focus: !detailOuvert });
  afficherToast(MESSAGES[effectif], true);
}

function annulerDerniere() {
  if (!E.annuler) return;
  if (E.annuler.vue) {
    E.vues.splice(E.annuler.index, 0, E.annuler.vue);
    stock.ecrire("vues", E.vues);
    E.annuler = null;
    toast.classList.remove("visible");
    render({ garder: true });
    return;
  }
  const { id, avant } = E.annuler;
  if (avant.decision) E.decisions[id] = avant.decision; else delete E.decisions[id];
  if (avant.vote) E.votes[id] = avant.vote; else delete E.votes[id];
  stock.ecrire("decisions", E.decisions);
  stock.ecrire("votes", E.votes);
  E.annuler = null;
  toast.classList.remove("visible");
  E.sel = id;
  render();
  selectionner(id);
}

// ---------- Actions déclarées dans le HTML (data-act) ----------
function changerEtat(valeur) {
  E.etat = valeur;
  const url = new URL(location.href);
  if (valeur === "normal") url.searchParams.delete("etat"); else url.searchParams.set("etat", valeur);
  history.replaceState(null, "", url);
  render();
}

function versVue(vue) {
  E.vue = vue;
  history.replaceState(null, "", vue === "reglages" ? "#reglages" : location.pathname + location.search.replace(/[?&]vue=reglages/, ""));
  render();
  scrollTo({ top: 0 });
}

const ACTIONS = {
  ouvrir: (el) => { const li = el.closest(".ligne"); if (li) ouvrirDetail(Number(li.dataset.id)); },
  lu: (el) => decider("lu", idDe(el)),
  "plus-tard": (el) => decider("plus_tard", idDe(el)),
  "pas-interesse": (el) => decider("pas_interesse", idDe(el)),
  fermer: () => fermerDetail(),
  precedent: () => deplacer(-1),
  suivant: () => deplacer(1),
  annuler: annulerDerniere,
  phrase: (el) => { const i = Number(el.dataset.i); E.ouverts.has(i) ? E.ouverts.delete(i) : E.ouverts.add(i); renderDetail(); panneau.querySelector(`[data-i="${i}"]`)?.focus({ preventScroll: true }); },
  domaine: (el) => { E.vue = "flux"; E.onglet = "trier"; E.domaine = el.dataset.pack || null; render(); },
  onglet: (el) => { E.vue = "flux"; E.onglet = el.dataset.onglet; E.domaine = null; E.detailId = null; render(); },
  "onglet-plus-tard": () => { E.onglet = "plus-tard"; changerEtat("normal"); },
  "onglet-trier": () => { E.onglet = "trier"; render(); },
  "deplier-urgents": () => { E.urgentsDeplies = true; render(); },
  "astuce-ok": () => { E.astuceVue = true; stock.ecrire("astuce", true); render(); },
  "vers-reglages": () => { if (E.etat !== "normal") changerEtat("normal"); versVue("reglages"); },
  recherche: () => rech.ouvrir(),
  tri: (el) => { E.tri = el.dataset.tri; render({ garder: true }); },
  "filtres-ouvrir": () => { E.panneau = !E.panneau; render({ garder: true }); if (E.panneau) app.scrollTop = 0; },
  filtre: (el) => { basculer(E.f, el.dataset.cle, el.dataset.val); render({ garder: true }); },
  "filtre-retirer": (el) => { retirer(E.f, el.dataset.cle, el.dataset.val); render({ garder: true }); },
  "filtres-effacer": () => { E.f = filtresVides(); render({ garder: true }); },
  "filtres-effacer-tout": () => { E.f = filtresVides(); E.domaine = null; render({ garder: true }); },
  "menu-vues": (el) => ouvrirMenuVues(el),
  "vue-appliquer": (el) => appliquerVue(el.dataset.id),
  "vue-nouvelle": (el) => nouvelleVue(el),
  "vue-renommer": (el) => { E.renVue = el.dataset.id; render({ garder: true }); },
  "vue-supprimer": (el) => supprimerVue(el.dataset.id),
  reessayer: () => { changerEtat("normal"); demarrer(); },
  bascule: (el) => modifierReglage(el.dataset.pack, (r) => ({ ...r, actif: !r.actif })),
  niveau: (el) => modifierReglage(el.dataset.pack, (r) => ({ ...r, niveau: el.dataset.niveau })),
  commencer: () => { stock.ecrire("reglages", E.reglages); changerEtat("normal"); },
};
// Les boutons de la ligne et du pied du détail agissent sur leur sujet, pas sur la sélection.
const idDe = (el) => { const li = el.closest(".ligne"); return li ? Number(li.dataset.id) : E.detailId ?? E.sel; };

function modifierReglage(pack, f) {
  E.reglages[pack] = f(E.reglages[pack]);
  stock.ecrire("reglages", E.reglages);
  const li = app.querySelector(`[data-pack="${pack}"]`)?.closest(".domaine-reglage");
  const nom = E.data.packs.find((p) => p.id === pack)?.nom ?? pack;
  const foc = document.activeElement?.dataset;
  if (li) li.outerHTML = domaineReglage(pack, nom, E.reglages[pack]);
  const cible = foc?.act === "niveau" ? `[data-pack="${pack}"][data-niveau="${foc.niveau}"]` : `[data-act="bascule"][data-pack="${pack}"]`;
  app.querySelector(cible)?.focus();
}

// ---------- Vues enregistrées ----------
function ouvrirMenuVues(ancre) {
  const r = ancre?.getBoundingClientRect() ?? { left: 16, bottom: 56, right: 16 };
  menuVues.style.top = `${Math.round(r.bottom + 4)}px`;
  menuVues.style.left = `${Math.max(8, Math.min(innerWidth - 296, Math.round(r.right - 288)))}px`;
  menuVues.showPopover?.();
}

function appliquerVue(id) {
  const v = E.vues.find((x) => x.id === id);
  if (!v) return;
  E.f = cloner(v.f);
  E.domaine = v.domaine ?? null;
  E.tri = v.tri ?? "importance";
  E.onglet = "trier";
  E.vue = "flux";
  E.panneau = false;
  E.sel = null;
  menuVues.hidePopover?.();
  render();
  app.scrollTop = 0;
}

function nouvelleVue(ancre) {
  const v = { id: `v${Date.now()}`, nom: `Vue ${E.vues.length + 1}`, f: cloner(E.f), domaine: E.domaine, tri: E.tri };
  E.vues.push(v);
  E.renVue = v.id;
  stock.ecrire("vues", E.vues);
  render({ garder: true });
  if (!LARGE_LATERAL.matches && !menuVues.matches(":popover-open")) {
    ouvrirMenuVues(barre.querySelector(".recherche-champ") ?? ancre);
    [...document.querySelectorAll(".vue-nom")].find((i) => i.offsetParent)?.select();
  }
}

function supprimerVue(id) {
  const index = E.vues.findIndex((v) => v.id === id);
  if (index < 0) return;
  const [vue] = E.vues.splice(index, 1);
  stock.ecrire("vues", E.vues);
  E.annuler = { vue, index };
  render({ garder: true });
  afficherToast(`Vue « ${vue.nom} » supprimée.`, true);
}

function validerNom(input) {
  if (E.renVue !== input.dataset.vue) return;
  const v = E.vues.find((x) => x.id === E.renVue);
  const nom = input.value.trim().slice(0, 40);
  if (v && nom) v.nom = nom;
  E.renVue = null;
  stock.ecrire("vues", E.vues);
  render({ garder: true });
}

function surNomVue(e) {
  const input = e.target.closest?.(".vue-nom");
  if (!input) return;
  if (e.type === "focusout") validerNom(input);
  else if (e.key === "Enter") { e.preventDefault(); validerNom(input); }
  else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); E.renVue = null; render({ garder: true }); }
}

function surClic(e) {
  const el = e.target.closest("[data-act]");
  if (!el) return;
  const act = ACTIONS[el.dataset.act];
  if (!act) return;
  e.stopPropagation();
  act(el);
}

// ---------- Clavier ----------
function surTouche(e) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); rech.ouvrir(); return; }
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const cible = e.target;
  if (e.key === "/" && !cible.matches?.("input, select, textarea")) { e.preventDefault(); rech.ouvrir(); return; }
  if (cible.matches?.("input, select, textarea") || document.querySelector("#demo:popover-open")) return;
  const surFlux = E.vue === "flux" && E.data && !["chargement", "erreur", "premier"].includes(E.etat);
  if (e.key === "Escape" && E.panneau) { e.preventDefault(); E.panneau = false; render({ garder: true }); return; }
  if (e.key === "Escape") { if (E.detailId != null && !large.matches) { e.preventDefault(); fermerDetail(); } return; }
  if (!surFlux) return;
  const touches = {
    j: () => deplacer(1), ArrowDown: () => deplacer(1), k: () => deplacer(-1), ArrowUp: () => deplacer(-1),
    f: () => { E.panneau = !E.panneau; render({ garder: true }); },
    l: () => decider("lu"), p: () => decider("plus_tard"), x: () => decider("pas_interesse"), u: annulerDerniere,
    Enter: () => { if (cible.closest("button, a, summary")) return false; ouvrirDetail(E.sel); },
  };
  let faire = touches[e.key];
  if (!faire && /^[0-5]$/.test(e.key)) {
    const n = Number(e.key);
    faire = () => { E.domaine = n === 0 ? null : domainesActifs()[n - 1] ?? E.domaine; render(); };
  }
  if (!faire || (e.key.startsWith("Arrow") && cible.closest(".detail"))) return;
  if (faire() !== false) e.preventDefault();
}

// ---------- Démarrage ----------
async function demarrer() {
  if (E.etat === "chargement") { render(); return; }
  try {
    E.data = await chargerDonnees();
  } catch {
    E.etat = "erreur";
  }
  if (E.data && params.get("detail")) {
    const id = Number(params.get("detail"));
    const premier = groupes(sujetsVisibles()).nouveaux[0];
    E.sel = id || premier?.id;
  }
  render();
  if (E.data && params.get("detail")) ouvrirDetail(E.sel);
  if (E.data && params.get("recherche")) rech.ouvrir(params.get("recherche"));
}

/** Choisir un résultat de recherche : on lève les filtres qui le masqueraient, puis on l'ouvre. */
function afficherSujet(id) {
  if (!tousLesSujets().some((s) => s.id === id)) return;
  E.vue = "flux";
  if (!sujetsVisibles().some((s) => s.id === id)) {
    const st = statutDe(E.decisions[id]);
    E.f = filtresVides();
    E.domaine = null;
    E.onglet = st === "plus_tard" ? "plus-tard" : "trier";
    if (st === "lu" || st === "pas_interesse") E.f.statut = [st];
  }
  E.urgentsDeplies = true;
  E.sel = id;
  render();
  ouvrirDetail(id);
  app.querySelector(`.ligne[data-id="${id}"]`)?.scrollIntoView({ block: "center" });
}

const rech = monterRecherche($("#recherche"), {
  candidats: () => (E.data ? tousLesSujets().filter((s) => passeReglages(s) && passeFiltres(s, E.f, ctxTemps()) && (!E.domaine || s.domaines.includes(E.domaine)) && (!E.f.statut.length || E.f.statut.includes(statutDe(E.decisions[s.id])))) : []),
  nbFiltres: () => nbActifs(E.f) + (E.domaine ? 1 : 0),
  maintenant: () => E.data.maintenant,
  surChoisir: afficherSujet,
});

app.addEventListener("click", surClic);
lateral.addEventListener("click", surClic);
menuVues.addEventListener("click", surClic);
barre.addEventListener("click", surClic);
for (const zone of [lateral, menuVues]) { zone.addEventListener("keydown", surNomVue); zone.addEventListener("focusout", surNomVue); }
app.addEventListener("toggle", (e) => { const d = e.target.dataset?.det; if (d) { if (e.target.open) E.dets.add(d); else E.dets.delete(d); } }, true);
large.addEventListener("change", render);
panneau.addEventListener("click", surClic);
toast.addEventListener("click", surClic);
document.addEventListener("keydown", surTouche);
document.querySelectorAll(".nav-lien").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); versVue(a.dataset.vue); }));
activerGestes(app, (id, type) => decider(type, id));
monterMenuDemo($("#demo"), { E, render, changerEtat, stock, reinitialiser: () => { E.decisions = {}; E.votes = {}; stock.ecrire("decisions", {}); stock.ecrire("votes", {}); E.urgentsDeplies = false; E.f = filtresVides(); E.domaine = null; E.vues = VUES_DEFAUT.map((v) => ({ ...v, f: cloner(v.f) })); stock.ecrire("vues", E.vues); render(); } });
render();
demarrer();
