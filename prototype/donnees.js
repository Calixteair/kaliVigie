// Chargement des données exportées, libellés en clair et formats de date.

export const FIABILITE = {
  verte: { classe: "verte", libelle: "Fiable", forme: "f-ok", gloss: "Source officielle, ou au moins 3 sources indépendantes dont une officielle ou de référence." },
  orange: { classe: "orange", libelle: "À confirmer", forme: "f-warn", gloss: "Pas encore assez de recoupements pour conclure : à lire avec prudence." },
  rouge: { classe: "rouge", libelle: "Fragile", forme: "f-bad", gloss: "Une seule source peu établie, ou des sources qui se contredisent." },
  nd: { classe: "nd", libelle: "Non évaluée", forme: "f-nd", gloss: "La fiabilité de ce sujet n'a pas encore été calculée." },
};

export const NIVEAUX_SOURCE = {
  officiel: { libelle: "Officielle", gloss: "L'émetteur du fait : autorité, éditeur, texte officiel." },
  reference: { libelle: "Référence", gloss: "Reconnue pour la rigueur de ses informations (agence, presse établie)." },
  media: { libelle: "Média", gloss: "Presse ou site d'information." },
  blog: { libelle: "Blog", gloss: "Avis ou analyse d'un auteur, sans rédaction." },
  communaute: { libelle: "Communauté", gloss: "Forum ou agrégateur : à recouper." },
};

export const DOMAINES_ORDRE = ["cyber", "ia", "geopolitique", "reglementation", "fuites"];
export const DOMAINES = {
  cyber: { court: "Cyber", desc: "Failles exploitées, incidents et avis des autorités." },
  ia: { court: "IA", desc: "Laboratoires, sécurité et alignement, incidents." },
  geopolitique: { court: "Géopolitique", desc: "Conflits et diplomatie, avec l'origine de chaque source." },
  reglementation: { court: "Réglementation", desc: "Textes et décisions du numérique, France et Union européenne." },
  fuites: { court: "Fuites", desc: "Fuites confirmées et revendications, vues par des sources publiques." },
};

export const NIVEAUX_VEILLE = {
  tout: { libelle: "Tout", seuil: 0, expl: "Tous les sujets, même ceux qui n'ont qu'une seule source." },
  important: { libelle: "Important", seuil: 0.4, expl: "Les sujets confirmés par plusieurs sources ou par une source officielle." },
  majeur: { libelle: "Majeur", seuil: 0.7, expl: "Seulement les sujets très couverts : quelques-uns par jour." },
};

const PAYS = { UA: "Ukraine", RU: "Russie", US: "États-Unis", UK: "Royaume-Uni", QA: "Qatar", FR: "France", CN: "Chine", IL: "Israël", DE: "Allemagne", EU: "Union européenne" };

/** « agence d'État UA » devient « Agence d'État, Ukraine ». */
export function origineEnClair(origine) {
  if (!origine) return null;
  const m = origine.match(/^(.*) ([A-Z]{2})$/);
  if (!m) return origine;
  const type = m[1].charAt(0).toUpperCase() + m[1].slice(1);
  return `${type}, ${PAYS[m[2]] ?? m[2]}`;
}

export async function chargerDonnees() {
  const rep = await fetch("donnees/sujets.json", { cache: "no-cache" });
  if (!rep.ok) throw new Error(`HTTP ${rep.status}`);
  const brut = await rep.json();
  const dates = brut.sujets.map((s) => Date.parse(s.dernier_nouveau)).filter(Number.isFinite);
  // « Maintenant » est calé sur l'export, pour que « nouveau » et les âges restent cohérents.
  const maintenant = Math.max(...dates) + 30 * 60 * 1000;
  const derniereVisite = maintenant - 24 * 3600 * 1000;
  const sujets = brut.sujets.map((s) => enrichir(s, derniereVisite));
  return { packs: brut.packs, sujets, maintenant, derniereVisite };
}

function enrichir(s, derniereVisite) {
  const t = Date.parse(s.dernier_nouveau);
  const evenements = [...s.evenements].sort((a, b) => Date.parse(b.date) - Date.parse(a.date));
  return { ...s, t, nouveau: t > derniereVisite, evenements, compact: s.resume.length === 0, ...completerExposition({ ...s, evenements }) };
}

export const CRITICITES = {
  critique: "Critique", elevee: "Élevée", moyenne: "Moyenne", faible: "Faible",
};
const NIVEAUX_CRIT = ["faible", "moyenne", "elevee", "critique"];
const PRODUITS_SUIVIS = /microsoft|fortinet|debian/i;

/**
 * Criticité, CVSS et « te concerne » : réels si l'export les fournit (colonnes du worker, migration 0005).
 * Repli simulé, signalé par `simule`, quand un champ manque (ancien export).
 */
function completerExposition(s) {
  const corps = [s.titre, ...s.resume.map((p) => p.phrase), ...s.evenements.map((e) => e.description), ...s.articles.flatMap((a) => [a.titre, a.extrait])].join(" ");
  const m = corps.match(/CVSS[^0-9]{0,20}(\d{1,2}(?:[.,]\d)?)/i);
  const cvss = m ? Math.min(10, parseFloat(m[1].replace(",", "."))) : null;
  const reel = s.criticite !== undefined && typeof s.concerne === "boolean";
  const revendication = s.domaines.includes("fuites") && ((s.criticite_raisons ?? []).some((r) => /revendication non confirmée/i.test(r)) || (s.articles.length > 0 && s.articles.every((a) => /ransomware\.live/i.test(a.source))));
  if (reel) return { cvss, revendication, simule: false };
  const cve = /CVE-\d{4}-\d{4,7}/.test(corps);
  const exploitee = s.urgent || /exploit/i.test(corps);
  let criticite = null;
  if (cve) {
    let n = cvss == null ? (exploitee ? 2 : 1) : cvss >= 9 ? 3 : cvss >= 7 ? 2 : cvss >= 4 ? 1 : 0;
    if (exploitee && cvss != null) n = Math.min(3, n + 1);
    criticite = NIVEAUX_CRIT[n];
  }
  return { cvss, criticite, concerne: PRODUITS_SUIVIS.test(corps), criticite_raisons: [], revendication, simule: true };
}

/** Sujets de démonstration pour les états limites : dérivés de vrais sujets, marqués `demo`. */
export function casLimites(sujets, derniereVisite) {
  const avecResume = sujets.filter((s) => s.resume.length >= 2 && s.fiabilite);
  const [a, b, c] = avecResume;
  if (!a || !b || !c) return [];
  const base = { demo: true, nouveau: true, t: derniereVisite + 3600 * 1000 };
  return [
    { ...a, ...base, id: -1, titre: `${a.titre} (démo : fiabilité non évaluée)`, fiabilite: null, raisons: [], importance: 0.99 },
    { ...b, ...base, id: -2, titre: `${b.titre} (démo : résumé vide)`, resume: [], compact: false, phrases_retirees: 3, importance: 0.98 },
    { ...c, ...base, id: -3, titre: `${c.titre} (démo : citations non vérifiées)`, resume_verifie: false, fidelite_controlee: false, relecture: "echec", importance: 0.97 },
  ];
}

const fmtHeure = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" });
const fmtJour = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short" });

/** Âge lisible : « il y a 3 h », « hier, 18:40 », « 9 nov. ». */
export function age(t, maintenant) {
  if (!Number.isFinite(t)) return "";
  const min = Math.round((maintenant - t) / 60000);
  if (min < 1) return "à l'instant";
  if (min < 60) return `il y a ${min} min`;
  if (min < 24 * 60) return `il y a ${Math.round(min / 60)} h`;
  if (min < 48 * 60) return `hier, ${fmtHeure.format(t)}`;
  return fmtJour.format(t).replace(".", "");
}

export function dateCourte(t) {
  return Number.isFinite(t) ? fmtJour.format(t).replace(".", "") : "date inconnue";
}

export function pluriel(n, un, plusieurs) {
  return `${n} ${n > 1 ? plusieurs : un}`;
}
