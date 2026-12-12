// Balayage au pointeur sur une ligne : droite = lu, gauche = plus tard.
// Les boutons visibles et le clavier font la même chose : le geste n'est jamais le seul chemin.
import type { Action } from 'svelte/action';

const SEUIL_PX = 88;
const DEMARRAGE_PX = 10;

export interface ParametresBalayage {
	surDecision: (action: 'lu' | 'plus_tard') => void;
}

interface Suivi {
	corps: HTMLElement;
	x: number;
	y: number;
	dx: number;
	actif: boolean;
	id: number;
}

function rendre(ligne: HTMLElement, corps: HTMLElement) {
	ligne.classList.add('retour');
	corps.style.transform = '';
	ligne.dataset.swipe = '';
	setTimeout(() => ligne.classList.remove('retour'), 240);
}

export const balayage: Action<HTMLElement, ParametresBalayage> = (ligne, parametres) => {
	let params = parametres;
	let suivi: Suivi | null = null;
	const corps = ligne.querySelector<HTMLElement>('.ligne-corps');
	if (!corps) return {};

	const debut = (e: PointerEvent) => {
		if (e.button > 0 || (e.target as Element).closest('.bouton-icone')) return;
		suivi = { corps, x: e.clientX, y: e.clientY, dx: 0, actif: false, id: e.pointerId };
	};
	const mouvement = (e: PointerEvent) => {
		if (!suivi || e.pointerId !== suivi.id) return;
		const dx = e.clientX - suivi.x;
		const dy = e.clientY - suivi.y;
		if (!suivi.actif) {
			if (Math.abs(dx) < DEMARRAGE_PX || Math.abs(dx) < Math.abs(dy) * 1.5) return;
			suivi.actif = true;
			ligne.classList.add('glisse');
			ligne.setPointerCapture?.(e.pointerId);
		}
		suivi.dx = dx;
		corps.style.transform = `translateX(${dx}px)`;
		ligne.dataset.swipe = Math.abs(dx) > SEUIL_PX ? (dx > 0 ? 'droite' : 'gauche') : '';
	};
	const fin = (e: PointerEvent) => {
		if (!suivi || e.pointerId !== suivi.id) return;
		const { dx, actif } = suivi;
		suivi = null;
		if (!actif) return;
		// Le clic qui suit un glissement ne doit pas ouvrir le détail.
		const bloque = (c: Event) => {
			c.stopPropagation();
			c.preventDefault();
		};
		ligne.addEventListener('click', bloque, { capture: true });
		setTimeout(() => ligne.removeEventListener('click', bloque, { capture: true }), 60);
		ligne.classList.remove('glisse');
		if (e.type === 'pointercancel' || Math.abs(dx) <= SEUIL_PX) return rendre(ligne, corps);
		corps.style.transform = `translateX(${dx > 0 ? 110 : -110}%)`;
		ligne.classList.add('envol');
		setTimeout(() => params.surDecision(dx > 0 ? 'lu' : 'plus_tard'), 170);
	};

	ligne.addEventListener('pointerdown', debut);
	ligne.addEventListener('pointermove', mouvement);
	ligne.addEventListener('pointerup', fin);
	ligne.addEventListener('pointercancel', fin);
	return {
		update(nouveaux) {
			params = nouveaux;
		},
		destroy() {
			ligne.removeEventListener('pointerdown', debut);
			ligne.removeEventListener('pointermove', mouvement);
			ligne.removeEventListener('pointerup', fin);
			ligne.removeEventListener('pointercancel', fin);
		}
	};
};
