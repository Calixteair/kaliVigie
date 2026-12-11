// Gabarits des filtres, de la recherche rapide et des vues enregistrées. Purs, sans effet de bord.
import { FIABILITE, CRITICITES, DOMAINES, origineEnClair, pluriel, age } from "./donnees.js";
import { PERIODES, STATUTS, BASCULES, puces, nbActifs } from "./filtres.js";
import { termesDe, surligner, extraitAutour } from "./recherche.js";
import { esc, icone, pastille } from "./vues.js";

const choix = (cle, val, actif, contenu, extra = "") =>
  `<button class="choix" data-act="filtre" data-cle="${cle}" data-val="${esc(val)}" aria-pressed="${actif}" ${extra}>${contenu}</button>`;
const bascule = (f, cle) => choix(cle, "", f[cle], BASCULES[cle]);
const groupe = (titre, corps, note = "") => `<fieldset class="pf-groupe"><legend>${titre}${note ? ` <span class="simule">${note}</span>` : ""}</legend><div class="pf-choix">${corps}</div></fieldset>`;

function listeDeroulante(titre, entrees, cle, f, dets, formater = (x) => x) {
  if (!entrees.length) return "";
  const n = f[cle].length;
  const lignes = entrees.map(([nom, nb]) => choix(cle, nom, f[cle].includes(nom), `${esc(formater(nom))} <span class="nb">${nb}</span>`)).join("");
  return `<details class="pf-liste" data-det="${cle}" ${dets.has(cle) ? "open" : ""}><summary>${titre}${n ? ` <span class="nb">${n} choisie${n > 1 ? "s" : ""}</span>` : ""}</summary><div class="pf-choix pf-defile">${lignes}</div></details>`;
}

export function panneauFiltres(f, dispo, total, dets) {
  const fiab = ["verte", "orange", "rouge", "nd"].map((k) => choix("fiab", k, f.fiab.includes(k), pastille(k === "nd" ? null : k))).join("");
  const expo = `${bascule(f, "urgent")}${bascule(f, "concerne")}${bascule(f, "ouUC")}`;
  const crit = Object.entries(CRITICITES).map(([k, l]) => choix("crit", k, f.crit.includes(k), l)).join("");
  const periode = PERIODES.map(([k, l]) => choix("periode", k, f.periode === k, l)).join("");
  const statut = STATUTS.map(([k, l]) => choix("statut", k, f.statut.includes(k), l)).join("");
  const verifier = `${bascule(f, "avert")}${bascule(f, "contra")}${bascule(f, "verif")}`;
  return `<section class="panneau-filtres" id="panneau" aria-label="Filtres">
    <div class="pf-tete"><h2>Filtres</h2><button class="bouton-icone" data-act="filtres-ouvrir" aria-label="Fermer les filtres">${icone("fermer")}</button></div>
    <div class="pf-grille">
      ${groupe("Fiabilité", fiab)}
      ${groupe("Urgence et exposition", `${expo}<span class="pf-sep"></span>${crit}`)}
      ${groupe("Période", periode)}
      ${groupe("Statut", statut)}
      ${groupe("À vérifier", verifier)}
      ${groupe("Couverture", bascule(f, "couv"))}
    </div>
    <div class="pf-listes">
      ${listeDeroulante("Sources", dispo.sources, "sources", f, dets)}
      ${listeDeroulante("Origine (géopolitique)", dispo.origines, "origines", f, dets, origineEnClair)}
    </div>
    <div class="pf-pied">
      <button class="lien-bouton" data-act="filtres-effacer" ${nbActifs(f) ? "" : "disabled"}>Tout effacer</button>
      <span class="pf-compte" id="compte-panneau">${pluriel(total, "sujet", "sujets")}</span>
      <button class="bouton principal" data-act="filtres-ouvrir">Terminé</button>
    </div>
  </section>`;
}

/** Puces amovibles, avec le nombre de résultats et « Tout effacer ». Vide si aucun filtre n'est actif. */
export function zonePuces(f, total, domaine, nomDomaine) {
  const actives = puces(f);
  if (!actives.length && !domaine) return "";
  const pastilles = actives.map((p) => `<li><span class="puce-active">${esc(p.lib)}<button data-act="filtre-retirer" data-cle="${p.cle}" data-val="${esc(p.val)}" aria-label="Retirer le filtre ${esc(p.lib)}">${icone("fermer", "icone-s")}</button></span></li>`).join("");
  const dom = domaine ? `<li><span class="puce-active">Domaine : ${esc(nomDomaine)}<button data-act="domaine" data-pack="" aria-label="Retirer le filtre Domaine ${esc(nomDomaine)}">${icone("fermer", "icone-s")}</button></span></li>` : "";
  return `<div class="puces-zone"><ul class="puces-actives" aria-label="Filtres actifs">${dom}${pastilles}</ul>
    <p class="puces-bilan" role="status"><span>${pluriel(total, "résultat", "résultats")}</span><button class="lien-bouton" data-act="filtres-effacer-tout">Tout effacer</button><button class="lien-bouton" data-act="vue-nouvelle">Enregistrer cette vue</button></p></div>`;
}

export function resultatsRecherche(resultats, q, actif, nbFiltres, maintenant) {
  const termes = termesDe(q);
  if (!termes.length) return `<p class="rech-vide">Tape un mot : titres, résumés, extraits d'articles et noms de sources.</p>`;
  if (!resultats.length) return `<p class="rech-vide" role="status">Aucun résultat pour « ${esc(q)} ».${nbFiltres ? " Les filtres actifs s'appliquent aussi à la recherche." : ""}</p>`;
  const lignes = resultats.slice(0, 8).map((s, i) => {
    const ex = extraitAutour(s, termes);
    return `<li role="option" id="rech-${i}" data-id="${s.id}" aria-selected="${i === actif}">
      <p class="r-titre">${surligner(s.titre, termes)}</p>
      <p class="r-meta">${pastille(s.fiabilite)}<span>${esc(s.domaines.map((d) => DOMAINES[d]?.court ?? d).join(", "))}</span><span>${esc(age(s.t, maintenant))}</span></p>
      ${ex ? `<p class="r-extrait">${surligner(ex, termes)}</p>` : ""}</li>`;
  }).join("");
  return `<ul role="listbox" id="rech-liste" aria-label="Résultats">${lignes}</ul>`;
}

export function pied(resultats, nbFiltres) {
  const n = resultats ? `${pluriel(resultats, "résultat", "résultats")} · ` : "";
  const filtres = nbFiltres ? ` · ${pluriel(nbFiltres, "filtre actif", "filtres actifs")}` : "";
  return `${n}↑ ↓ pour choisir, Entrée pour ouvrir, Échap pour fermer${filtres}`;
}

/** Liste des vues : même gabarit dans la barre latérale et dans le menu mobile. */
export function vuesHtml(vues, { actuelle, renommer, comptes }) {
  const items = vues.map((v) => {
    if (v.id === renommer) return `<li class="vue vue-edition"><input class="vue-nom" data-vue="${v.id}" value="${esc(v.nom)}" maxlength="40" aria-label="Nom de la vue"></li>`;
    return `<li class="vue"><button class="lat-item" data-act="vue-appliquer" data-id="${v.id}" aria-pressed="${actuelle === v.id}"><span class="vue-lib">${esc(v.nom)}</span><span class="lat-fin"><span class="nb">${comptes[v.id] ?? 0}</span></span></button>
      <span class="vue-actions"><button class="bouton-icone" data-act="vue-renommer" data-id="${v.id}" aria-label="Renommer la vue ${esc(v.nom)}" title="Renommer">${icone("crayon", "icone-s")}</button><button class="bouton-icone" data-act="vue-supprimer" data-id="${v.id}" aria-label="Supprimer la vue ${esc(v.nom)}" title="Supprimer">${icone("corbeille", "icone-s")}</button></span></li>`;
  }).join("");
  return `<ul class="vues-liste">${items || '<li class="vue-aucune">Aucune vue enregistrée.</li>'}</ul>
    <button class="lat-item lat-ajout" data-act="vue-nouvelle">${icone("plus", "icone-s")}Enregistrer la vue en cours</button>`;
}
