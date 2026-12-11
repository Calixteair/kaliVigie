// Modèle des filtres : état pur, sans DOM. Tous les filtres se combinent par ET.
import { FIABILITE, CRITICITES, origineEnClair } from "./donnees.js";

export const PERIODES = [["tout", "Tout"], ["jour", "Aujourd'hui"], ["7j", "7 jours"], ["30j", "30 jours"], ["visite", "Depuis ma dernière visite"]];
export const STATUTS = [["non-lu", "Non lus"], ["lu", "Lus"], ["plus_tard", "Plus tard"], ["pas_interesse", "Pas intéressé"]];
export const BASCULES = {
  urgent: "Urgent seulement", concerne: "Te concerne seulement", ouUC: "Urgent ou te concerne",
  avert: "Avertissement de relecture", contra: "Sources contradictoires", verif: "Vérification incomplète", couv: "2 sources indépendantes ou plus",
};
const LISTES = ["fiab", "crit", "statut", "sources", "origines"];
const JOUR = 24 * 3600 * 1000;

export const filtresVides = () => ({
  fiab: [], crit: [], statut: [], sources: [], origines: [], periode: "tout",
  urgent: false, concerne: false, ouUC: false, avert: false, contra: false, verif: false, couv: false,
});
export const cloner = (f) => JSON.parse(JSON.stringify({ ...filtresVides(), ...f }));
export const egaux = (a, b) => JSON.stringify(cloner(a)) === JSON.stringify(cloner(b));

export const statutDe = (decision) => (decision === "plus_tard" ? "plus_tard" : decision === "lu" ? "lu" : decision === "pas_interesse" ? "pas_interesse" : "non-lu");

export function nbActifs(f) {
  return LISTES.reduce((n, k) => n + f[k].length, 0) + Object.keys(BASCULES).filter((k) => f[k]).length + (f.periode !== "tout" ? 1 : 0);
}

/** `ctx` = { maintenant, derniereVisite }. Le statut se règle dans le flux (voir app.js), pas ici. */
export function passeFiltres(s, f, ctx) {
  if (f.fiab.length && !f.fiab.includes(s.fiabilite ?? "nd")) return false;
  if (f.crit.length && !f.crit.includes(s.criticite)) return false;
  if (f.urgent && !s.urgent) return false;
  if (f.concerne && !s.concerne) return false;
  if (f.ouUC && !(s.urgent || s.concerne)) return false;
  if (f.avert && !(s.relecture === "probleme" && s.avertissement)) return false;
  if (f.contra && !s.contradiction) return false;
  if (f.verif && !(s.resume.length && (!s.resume_verifie || !s.fidelite_controlee))) return false;
  if (f.couv && s.sources_independantes < 2) return false;
  if (f.sources.length && !s.articles.some((a) => f.sources.includes(a.source))) return false;
  if (f.origines.length && !s.articles.some((a) => f.origines.includes(a.origine))) return false;
  return passePeriode(s, f.periode, ctx);
}

function passePeriode(s, periode, ctx) {
  if (periode === "jour") return s.t > ctx.maintenant - JOUR;
  if (periode === "7j") return s.t > ctx.maintenant - 7 * JOUR;
  if (periode === "30j") return s.t > ctx.maintenant - 30 * JOUR;
  if (periode === "visite") return s.t > ctx.derniereVisite;
  return true;
}

const libelleStatut = Object.fromEntries(STATUTS);
const libellePeriode = Object.fromEntries(PERIODES);

/** Puces amovibles : { cle, val, lib }. val vaut "" pour les bascules et la période. */
export function puces(f) {
  const out = [];
  f.fiab.forEach((v) => out.push({ cle: "fiab", val: v, lib: FIABILITE[v].libelle }));
  Object.keys(BASCULES).filter((k) => f[k]).forEach((k) => out.push({ cle: k, val: "", lib: BASCULES[k] }));
  f.crit.forEach((v) => out.push({ cle: "crit", val: v, lib: `Criticité ${CRITICITES[v].toLowerCase()}` }));
  if (f.periode !== "tout") out.push({ cle: "periode", val: "", lib: libellePeriode[f.periode] });
  f.statut.forEach((v) => out.push({ cle: "statut", val: v, lib: libelleStatut[v] }));
  f.sources.forEach((v) => out.push({ cle: "sources", val: v, lib: `Source : ${v}` }));
  f.origines.forEach((v) => out.push({ cle: "origines", val: v, lib: `Origine : ${origineEnClair(v)}` }));
  return out;
}

export function basculer(f, cle, val) {
  if (LISTES.includes(cle)) {
    const i = f[cle].indexOf(val);
    if (i >= 0) f[cle].splice(i, 1); else f[cle].push(val);
  } else if (cle === "periode") f.periode = val;
  else f[cle] = !f[cle];
}

export function retirer(f, cle, val) {
  if (LISTES.includes(cle)) f[cle] = f[cle].filter((v) => v !== val);
  else if (cle === "periode") f.periode = "tout";
  else f[cle] = false;
}

const compter = (valeurs) => [...valeurs.reduce((m, v) => m.set(v, (m.get(v) ?? 0) + 1), new Map())].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "fr"));

/** Sources et origines présentes dans les données, avec le nombre de sujets. */
export function sourcesDisponibles(sujets) {
  const sources = compter(sujets.flatMap((s) => [...new Set(s.articles.map((a) => a.source))]));
  const origines = compter(sujets.flatMap((s) => [...new Set(s.articles.map((a) => a.origine).filter(Boolean))]));
  return { sources, origines };
}
