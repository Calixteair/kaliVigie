// Recherche rapide : panneau ancré en haut, non bloquant (pas de fond, la page reste utilisable).
import { chercher } from "./recherche.js";
import { resultatsRecherche, pied } from "./vues-filtres.js";
import { icone } from "./vues.js";

/** deps : candidats() sujets filtrés, nbFiltres(), maintenant(), surChoisir(id). */
export function monterRecherche(racine, deps) {
  let q = "";
  let actif = 0;
  let resultats = [];
  let retour = null;

  const ouverte = () => !racine.hidden;
  const input = () => racine.querySelector("#rech-input");

  function majResultats() {
    racine.querySelector(".rech-corps").innerHTML = resultatsRecherche(resultats, q, actif, deps.nbFiltres(), deps.maintenant());
    racine.querySelector(".rech-pied").textContent = pied(resultats.length, deps.nbFiltres());
    input().setAttribute("aria-activedescendant", resultats.length ? `rech-${actif}` : "");
    racine.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }

  function fermer() {
    if (!ouverte()) return;
    racine.hidden = true;
    retour?.focus?.({ preventScroll: true });
  }

  function choisir(i) {
    const s = resultats[i];
    if (!s) return;
    fermer();
    deps.surChoisir(s.id);
  }

  function ouvrir(texte = "") {
    retour = document.activeElement;
    q = texte;
    actif = 0;
    racine.hidden = false;
    racine.innerHTML = `<div class="rech-champ">${icone("loupe")}<input id="rech-input" type="search" role="combobox" aria-expanded="true" aria-controls="rech-liste" aria-label="Rechercher dans les sujets" placeholder="Rechercher dans les sujets" autocomplete="off" spellcheck="false" value=""></div>
      <div class="rech-corps"></div><p class="rech-pied"></p>`;
    input().value = q;
    resultats = chercher(deps.candidats(), q);
    majResultats();
    input().focus();
  }

  racine.addEventListener("input", (e) => {
    if (e.target.id !== "rech-input") return;
    q = e.target.value;
    actif = 0;
    resultats = chercher(deps.candidats(), q);
    majResultats();
  });
  racine.addEventListener("keydown", (e) => {
    const n = Math.min(resultats.length, 8);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(); }
    else if (e.key === "ArrowDown" && n) { e.preventDefault(); actif = (actif + 1) % n; majResultats(); }
    else if (e.key === "ArrowUp" && n) { e.preventDefault(); actif = (actif - 1 + n) % n; majResultats(); }
    else if (e.key === "Enter") { e.preventDefault(); choisir(actif); }
  });
  racine.addEventListener("click", (e) => {
    const li = e.target.closest("[data-id]");
    if (li) choisir([...li.parentElement.children].indexOf(li));
  });
  document.addEventListener("pointerdown", (e) => {
    if (ouverte() && !racine.contains(e.target) && !e.target.closest(".recherche-champ")) fermer();
  });

  return { ouvrir, fermer, ouverte };
}
