// Gabarits HTML purs : aucune lecture du DOM, aucun effet de bord.
import {
  FIABILITE, NIVEAUX_SOURCE, DOMAINES, DOMAINES_ORDRE, NIVEAUX_VEILLE,
  origineEnClair, age, dateCourte, pluriel, CRITICITES,
} from "./donnees.js";

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
const ID_RE = /\b(CVE-\d{4}-\d{4,7}|\d{4}\/\d{1,4}\/UE|[0-9]{4}[A-Z]{1}[0-9]{4})\b/g;
/** Échappe puis met les identifiants (CVE, numéros de texte) en mono. */
export const texte = (t) => esc(t).replace(ID_RE, '<code class="id">$1</code>');
const urlSure = (u) => (/^https?:\/\//i.test(u ?? "") ? esc(u) : "#");

export const icone = (nom, classe = "") => `<svg class="icone ${classe}" aria-hidden="true"><use href="#i-${nom}"/></svg>`;

export function pastille(fiab) {
  const f = FIABILITE[fiab ?? "nd"];
  return `<span class="fiab fiab-${f.classe}"><svg aria-hidden="true"><use href="#${f.forme}"/></svg>${f.libelle}</span>`;
}

const domainesTxt = (s) => s.domaines.map((d) => DOMAINES[d]?.court ?? d).join(", ");
const resumeTxt = (s) => s.resume.map((p) => p.phrase).join(" ");
const extraitTxt = (s) => s.articles.find((a) => a.extrait)?.extrait ?? "";

function alertesLigne(s) {
  const out = [];
  if (s.revendication) out.push("Revendication non confirmée.");
  if (s.relecture === "probleme" && s.avertissement) out.push(s.avertissement);
  else if (s.relecture === "echec") out.push("Non relu : la relecture n'a pas abouti.");
  if (s.resume.length && !s.resume_verifie) out.push("Citations non vérifiées.");
  if (!s.resume.length && s.phrases_retirees > 0) out.push("Résumé retiré : aucune phrase n'a pu être vérifiée.");
  return out.map((t) => `<p class="alerte">${icone("info", "icone-s")}<span>${esc(t)}</span></p>`).join("");
}

function piedLigne(s) {
  if (s.compact) {
    const a = s.articles[0];
    return a ? esc(a.source) : "Source inconnue";
  }
  return pluriel(s.sources_independantes, "source indépendante", "sources indépendantes");
}

export function boutonsTri(tab, classe = "actions-ligne") {
  const plus = tab === "plus-tard" ? ["Remettre à trier", "p"] : ["Plus tard", "p"];
  return `<div class="${classe}">
    <button class="bouton-icone" data-act="lu" aria-label="Lu" title="Lu (l)">${icone("check")}</button>
    <button class="bouton-icone" data-act="plus-tard" aria-label="${plus[0]}" title="${plus[0]} (p)">${icone("horloge")}</button>
    <button class="bouton-icone" data-act="pas-interesse" aria-label="Pas intéressé" title="Pas intéressé (x)">${icone("masquer")}</button>
  </div>`;
}

export function ligne(s, o) {
  const resume = s.compact || !s.resume.length ? extraitTxt(s) : resumeTxt(s);
  const dernier = s.evenements[0]?.description;
  const classes = ["ligne", o.selectionnee && "selectionnee", s.compact && "compacte", !s.nouveau && "deja-vu"].filter(Boolean).join(" ");
  return `<li class="${classes}" data-id="${s.id}" tabindex="${o.selectionnee ? 0 : -1}" aria-label="${esc(s.titre)}">
    <div class="ligne-fond" aria-hidden="true">
      <span class="fond-lu">${icone("check")}Lu</span><span class="fond-plus">Plus tard${icone("horloge")}</span>
    </div>
    <div class="ligne-corps" data-act="ouvrir">
      ${s.nouveau ? '<span class="point-nouveau" title="Nouveau depuis ta dernière visite"></span>' : ""}
      <div class="ligne-meta">
        ${pastille(s.fiabilite)}${o.marqueUrgent && s.urgent ? `<span class="urgent-marque">${icone("drapeau", "icone-s")}Urgent</span>` : ""}${s.concerne ? '<span class="concerne-marque">Te concerne</span>' : ""}
        <span class="dom">${esc(domainesTxt(s))}<span class="srcs-meta"> · ${piedLigne(s)}</span></span>
        <span class="age">${esc(age(s.t, o.maintenant))}</span>
      </div>
      <h3 class="titre"><button data-act="ouvrir">${texte(s.titre)}</button></h3>
      ${resume ? `<p class="resume">${esc(resume)}</p>` : ""}
      ${s.nouveau && dernier && !s.compact ? `<p class="nouveau-txt">Nouveau : ${texte(dernier)}</p>` : ""}
      ${alertesLigne(s)}
      <div class="ligne-pied"><span class="srcs-pied">${piedLigne(s)}</span>${boutonsTri(o.onglet)}</div>
    </div>
  </li>`;
}

export function squelettes(n = 7) {
  const un = `<li class="squelette" aria-hidden="true"><span class="sq" style="width:34%"></span><span class="sq l" style="width:88%"></span><span class="sq" style="width:96%"></span><span class="sq" style="width:62%"></span></li>`;
  return `<ol aria-busy="true" aria-label="Chargement des sujets">${un.repeat(n)}</ol>`;
}

export function etat(cle, actions = {}) {
  const textes = {
    vide: ["Rien de nouveau depuis ce matin", "La veille se met à jour toutes les 10 minutes. Reviens plus tard, ou relis ce que tu as mis de côté."],
    "tout-trie": ["Tout est trié", "Tu as fait le tour de tes domaines. Les prochains sujets apparaîtront ici dès qu'ils sont publiés."],
    erreur: ["Impossible de charger les sujets", "Le serveur ne répond pas. Tes tris restent gardés sur cet appareil. Vérifie ta connexion, puis réessaie."],
    aucun: ["Aucun sujet ne correspond", "Aucun sujet ne passe tous les filtres actifs. Retire-en un, ou efface-les tous."],
    "plus-tard-vide": ["Rien de mis de côté", "Les sujets que tu marques « Plus tard » se retrouvent ici."],
  }[cle];
  const boutons = (actions[cle] ?? []).map((b) => `<button class="bouton ${b.principal ? "principal" : ""}" data-act="${b.act}">${esc(b.libelle)}</button>`).join("");
  return `<section class="etat" role="${cle === "erreur" ? "alert" : "status"}"><h2>${textes[0]}</h2><p>${textes[1]}</p>${boutons ? `<div class="etat-actions">${boutons}</div>` : ""}</section>`;
}

const resumePhrase = (p, i, s, ouvert) => {
  const art = s.articles.find((a) => a.id === p.article_id);
  const niv = NIVEAUX_SOURCE[art?.niveau]?.libelle;
  return `<li class="phrase">
    <button aria-expanded="${ouvert}" aria-controls="cit-${i}" data-act="phrase" data-i="${i}">
      <span class="num">${i + 1}</span><span class="texte">${texte(p.phrase)}</span>${icone("chevron", "chevron")}
    </button>
    <div class="citation" id="cit-${i}" ${ouvert ? "" : "hidden"}>
      <blockquote>${esc(p.citation)}</blockquote>
      ${art ? `<p class="src"><span>${esc(art.source)} · ${esc(niv ?? "")}</span><a href="${urlSure(art.url)}" target="_blank" rel="noopener noreferrer">Lire l'article ${icone("externe", "icone-s")}</a></p>` : '<p class="src">Article source non disponible dans cet export.</p>'}
    </div>
  </li>`;
};

function sectionResume(s, ouverts) {
  if (s.resume.length) return `<ol class="phrases">${s.resume.map((p, i) => resumePhrase(p, i, s, ouverts.has(i))).join("")}</ol>`;
  if (s.phrases_retirees > 0) return `<p>Le résumé a été écarté : aucune de ses phrases n'a pu être rattachée à une citation vérifiée. Les sources ci-dessous font foi.</p>`;
  return `<p>Pas encore de résumé. Il est écrit quand un sujet est confirmé par plusieurs sources ou devient nouveau. L'extrait de la source est en bas de page.</p>`;
}

/** Criticité et « te concerne » ; le repli simulé (ancien export) est signalé dans l'info-bulle. */
function exposition(s) {
  const t = s.simule ? ' title="Valeur simulée"' : "";
  const crit = s.criticite ? `<span${t}>Criticité ${esc(CRITICITES[s.criticite].toLowerCase())}${s.cvss != null ? ` (CVSS ${s.cvss})` : ""}</span>` : "";
  return `${crit}${s.concerne ? `<span${t}>Te concerne</span>` : ""}`;
}

/** Raisons de la criticité (gravité et exposition), séparées des raisons de fiabilité. */
function blocCriticite(s) {
  const raisons = (s.criticite_raisons ?? []).filter((r) => !/revendication non confirmée/i.test(r));
  if (!raisons.length) return "";
  const titre = s.criticite ? `Criticité ${CRITICITES[s.criticite].toLowerCase()}` : "Exposition";
  const lignes = raisons.map((r) => `<li>${esc(r)}</li>`).join("");
  return `<div class="fiab-bloc crit-bloc"><p class="crit-titre">${esc(titre)}</p><ul class="raisons">${lignes}</ul></div>`;
}

function avertissements(s) {
  const l = [];
  const ajoute = (titre, corps) => l.push(`<p class="avert">${icone("info")}<span><strong>${titre}</strong> ${esc(corps)}</span></p>`);
  if (s.revendication) ajoute("Revendication non confirmée.", "Un groupe annonce cette fuite ; aucune source indépendante ne l'a vérifiée.");
  if (s.relecture === "probleme" && s.avertissement) ajoute("Relecture.", s.avertissement + ".");
  if (s.relecture === "echec") ajoute("Non relu.", "La relecture automatique n'a pas abouti.");
  if (s.contradiction) ajoute("Sources contradictoires.", "Les sources ne disent pas la même chose sur ce sujet.");
  if (s.resume.length && !s.resume_verifie) ajoute("Citations non vérifiées.", "Certaines citations n'ont pas été retrouvées dans l'article cité.");
  if (s.resume.length && !s.fidelite_controlee) ajoute("Fidélité non contrôlée.", "Le résumé n'a pas été comparé aux sources par un second contrôle.");
  if (s.phrases_retirees > 0 && s.resume.length) ajoute(pluriel(s.phrases_retirees, "phrase retirée.", "phrases retirées."), "Leur citation était absente ou infidèle, elles ne figurent pas dans le résumé.");
  return l.length ? `<div class="avertissements" role="group" aria-label="Avertissements">${l.join("")}</div>` : "";
}

function blocFiabilite(s) {
  const f = FIABILITE[s.fiabilite ?? "nd"];
  const liste = s.raisons.join(", ").replace(/, ([^,]*)$/, " et $1");
  const phrase = liste ? `${liste.charAt(0).toUpperCase()}${liste.slice(1)}.` : "";
  return `<div class="fiab-bloc">${pastille(s.fiabilite)}${phrase ? `<p>${esc(phrase)}</p>` : ""}<p class="gloss">${esc(f.gloss)}</p></div>`;
}

function chronologie(s) {
  if (!s.evenements.length) return "";
  const items = s.evenements.map((e, i) => `<li class="${i === 0 && s.nouveau ? "" : "ancien"}"><span class="quand">${esc(dateCourte(Date.parse(e.date)))}</span><span class="quoi">${texte(e.description)}</span></li>`);
  return `<section class="sec"><h2>Ce qui a changé</h2><ol class="chrono">${items.join("")}</ol></section>`;
}

function sourcesHtml(s) {
  const items = s.articles.map((a) => {
    const niv = NIVEAUX_SOURCE[a.niveau]?.libelle ?? a.niveau;
    const orig = origineEnClair(a.origine);
    return `<li class="source">
      <p class="t"><a href="${urlSure(a.url)}" target="_blank" rel="noopener noreferrer">${texte(a.titre)}</a></p>
      <p class="m"><b>${esc(a.source)}</b><span>${esc(niv)}</span>${a.primaire ? "<span>Source primaire</span>" : ""}${orig ? `<span>${esc(orig)}</span>` : ""}<span>${esc(dateCourte(Date.parse(a.date)))}</span></p>
      ${a.extrait ? `<p class="ex">${esc(a.extrait)}</p>` : ""}
    </li>`;
  });
  const legende = Object.values(NIVEAUX_SOURCE).map((n) => `<dt>${n.libelle}</dt><dd>${n.gloss}</dd>`).join("");
  return `<section class="sec"><h2>Sources <span class="nb">${s.articles.length}</span></h2><ol class="sources">${items.join("")}</ol>
    <details class="legende"><summary>Que veulent dire ces niveaux ?</summary><dl>${legende}</dl></details></section>`;
}

export function detail(s, o) {
  const relu = s.relecture === "ok" ? "<span>Relu, rien à signaler</span>" : "";
  return `<div class="detail-barre">
      <button class="bouton-icone" data-act="fermer" aria-label="Fermer le détail" title="Fermer (Échap)">${icone("fermer")}</button>
      <span class="pos">${o.position}</span>
      <button class="bouton-icone" data-act="precedent" aria-label="Sujet précédent" title="Précédent (k)">${icone("haut")}</button>
      <button class="bouton-icone" data-act="suivant" aria-label="Sujet suivant" title="Suivant (j)">${icone("bas")}</button>
    </div>
    <div class="detail-corps">
      <header class="detail-entete">
        <div class="detail-meta">${s.urgent ? `<span class="urgent-marque">${icone("drapeau", "icone-s")}Urgent</span>` : ""}<span>${esc(domainesTxt(s))}</span><span>${esc(age(s.t, o.maintenant))}</span>${relu}${exposition(s)}</div>
        <h1 tabindex="-1" id="detail-titre">${texte(s.titre)}</h1>
      </header>
      ${blocFiabilite(s)}
      ${blocCriticite(s)}
      ${avertissements(s)}
      <section class="sec"><h2>Résumé</h2>${sectionResume(s, o.ouverts)}</section>
      ${chronologie(s)}
      ${sourcesHtml(s)}
    </div>
    <div class="detail-pied">
      <button class="bouton principal" data-act="lu">${icone("check")}Lu <span class="touche">l</span></button>
      <button class="bouton" data-act="plus-tard">${icone("horloge")}${o.onglet === "plus-tard" ? "Remettre à trier" : "Plus tard"} <span class="touche">p</span></button>
      <button class="bouton" data-act="pas-interesse">${icone("masquer")}Pas intéressé <span class="touche">x</span></button>
    </div>`;
}

export function domaineReglage(id, nom, r) {
  const niveaux = Object.entries(NIVEAUX_VEILLE).map(([k, n]) => `<button class="niveau" role="radio" aria-checked="${r.niveau === k}" data-act="niveau" data-pack="${id}" data-niveau="${k}" ${r.actif ? "" : "disabled"}>${n.libelle}</button>`).join("");
  return `<li class="domaine-reglage ${r.actif ? "" : "inactif"}">
    <div class="dr-tete">
      <div><p class="dr-nom" id="dr-${id}">${esc(nom)}</p><p class="dr-desc">${esc(DOMAINES[id]?.desc ?? "")}</p></div>
      <button class="interrupteur" role="switch" aria-checked="${r.actif}" aria-labelledby="dr-${id}" data-act="bascule" data-pack="${id}"></button>
    </div>
    <div class="niveaux" role="radiogroup" aria-label="Niveau pour ${esc(nom)}">${niveaux}</div>
    <p class="niveau-expl">${r.actif ? NIVEAUX_VEILLE[r.niveau].expl : "Domaine désactivé : rien n'apparaît dans le flux."}</p>
  </li>`;
}

export function reglages(packs, reglagesUtilisateur, premier) {
  const ordre = DOMAINES_ORDRE.map((id) => packs.find((p) => p.id === id)).filter(Boolean);
  const liste = ordre.map((p) => domaineReglage(p.id, p.nom, reglagesUtilisateur[p.id])).join("");
  const aide = premier ? "" : aideReglages();
  return `<div class="reglages-coque"><div class="reglages">
    <h1>${premier ? "Choisis tes domaines" : "Domaines"}</h1>
    <p class="intro">${premier ? "Active ceux que tu veux suivre, puis règle la quantité. Tu pourras tout changer plus tard." : "Active un domaine et choisis la quantité de sujets qui remontent."}</p>
    <ul>${liste}</ul>
    ${premier ? `<div class="reglages-pied"><button class="bouton principal" data-act="commencer">Commencer la veille</button></div>` : ""}
  </div>${aide}</div>`;
}

/** Repères de lecture, affichés à côté des réglages sur grand écran. */
function aideReglages() {
  const niveaux = Object.values(NIVEAUX_VEILLE).map((n) => `<dt>${n.libelle}</dt><dd>${n.expl}</dd>`).join("");
  const fiab = ["verte", "orange", "rouge", "nd"].map((k) => `<dt>${pastille(k === "nd" ? null : k)}</dt><dd>${FIABILITE[k].gloss}</dd>`).join("");
  return `<aside class="aide" aria-label="Repères"><h2>Quantité</h2><dl>${niveaux}</dl><h2>Fiabilité</h2><dl class="aide-fiab">${fiab}</dl></aside>`;
}
