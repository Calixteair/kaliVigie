// Menu de démonstration : états du brief, thème, police, cas limites. Hors produit.

const ETATS = [
  ["normal", "Flux normal"], ["vide", "Flux vide"], ["chargement", "Chargement"], ["erreur", "Erreur"],
  ["premier", "Premier lancement"], ["tout-trie", "Tout trié"],
];
const THEMES = [["auto", "Système"], ["clair", "Clair"], ["sombre", "Sombre"]];
const POLICES = [
  ["schibsted", "Schibsted Grotesk", "'Schibsted Grotesk'"],
  ["instrument", "Instrument Sans", "'Instrument Sans'"],
  ["atkinson", "Atkinson Hyperlegible Next", "'Atkinson Hyperlegible Next'"],
];

const radios = (nom, liste, courant) => liste.map(([v, l, f]) =>
  `<label><input type="radio" name="${nom}" value="${v}" ${v === courant ? "checked" : ""}><span ${f ? `class="police-n" style="font-family:${f}"` : ""}>${l}</span></label>`).join("");

export function monterMenuDemo(racine, { E, render, changerEtat, stock, reinitialiser }) {
  racine.innerHTML = `
    <fieldset><legend>État de l'écran</legend>${radios("etat", ETATS, E.etat)}</fieldset>
    <fieldset><legend>Thème</legend>${radios("theme", THEMES, E.prefs.theme)}</fieldset>
    <fieldset><legend>Police</legend>${radios("police", POLICES, E.prefs.police)}</fieldset>
    <fieldset><legend>Cas limites</legend>
      <label><input type="checkbox" name="cas" ${E.cas ? "checked" : ""}>Ajouter 3 sujets (non évalué, résumé vide, non vérifié)</label>
    </fieldset>
    <p class="demo-note">Criticité et « te concerne » viennent du worker. Seul repli : si l'export ne les contient pas, <code>donnees.js</code> les <strong>simule</strong> (signalé « Valeur simulée »).</p>
    <button class="bouton" type="button" data-reset>Remettre tris, filtres et vues à zéro</button>`;
  racine.addEventListener("change", (e) => {
    const { name, value, checked } = e.target;
    if (name === "etat") changerEtat(value);
    if (name === "theme") { E.prefs.theme = value; stock.ecrire("theme", value); render(); }
    if (name === "police") { E.prefs.police = value; stock.ecrire("police", value); render(); }
    if (name === "cas") { E.cas = checked; render(); }
  });
  racine.addEventListener("click", (e) => { if (e.target.closest("[data-reset]")) reinitialiser(); });
}
