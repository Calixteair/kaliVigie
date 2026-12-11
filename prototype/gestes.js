// Balayage au pointeur ou au toucher sur les lignes : droite = lu, gauche = plus tard.
// Les boutons visibles et le clavier font la même chose : le geste n'est jamais le seul chemin.

const SEUIL_PX = 88;
const DEMARRAGE_PX = 10;

export function activerGestes(conteneur, surDecision) {
  let suivi = null;

  conteneur.addEventListener("pointerdown", (e) => {
    const ligne = e.target.closest(".ligne");
    if (!ligne || e.button > 0 || e.target.closest(".bouton-icone, a")) return;
    suivi = { ligne, corps: ligne.querySelector(".ligne-corps"), x: e.clientX, y: e.clientY, dx: 0, actif: false, id: e.pointerId };
  });

  conteneur.addEventListener("pointermove", (e) => {
    if (!suivi || e.pointerId !== suivi.id) return;
    const dx = e.clientX - suivi.x;
    const dy = e.clientY - suivi.y;
    if (!suivi.actif) {
      if (Math.abs(dx) < DEMARRAGE_PX || Math.abs(dx) < Math.abs(dy) * 1.5) return;
      suivi.actif = true;
      suivi.ligne.classList.add("glisse");
      suivi.ligne.setPointerCapture?.(e.pointerId);
    }
    suivi.dx = dx;
    suivi.corps.style.transform = `translateX(${dx}px)`;
    suivi.ligne.dataset.swipe = Math.abs(dx) > SEUIL_PX ? (dx > 0 ? "droite" : "gauche") : "";
  });

  const fin = (e) => {
    if (!suivi || e.pointerId !== suivi.id) return;
    const { ligne, corps, dx, actif } = suivi;
    suivi = null;
    if (!actif) return;
    // Le clic qui suit un glissement ne doit pas ouvrir le détail.
    const bloque = (c) => { c.stopPropagation(); c.preventDefault(); };
    conteneur.addEventListener("click", bloque, { capture: true });
    setTimeout(() => conteneur.removeEventListener("click", bloque, { capture: true }), 60);
    ligne.classList.remove("glisse");
    if (e.type === "pointercancel" || Math.abs(dx) <= SEUIL_PX) return rendre(ligne, corps);
    const type = dx > 0 ? "lu" : "plus_tard";
    corps.style.transform = `translateX(${dx > 0 ? 110 : -110}%)`;
    ligne.classList.add("envol");
    setTimeout(() => surDecision(Number(ligne.dataset.id), type), 170);
  };
  conteneur.addEventListener("pointerup", fin);
  conteneur.addEventListener("pointercancel", fin);
}

function rendre(ligne, corps) {
  ligne.classList.add("retour");
  corps.style.transform = "";
  ligne.dataset.swipe = "";
  setTimeout(() => ligne.classList.remove("retour"), 240);
}
