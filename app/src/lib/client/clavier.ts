// Raccourcis clavier : traduction d'un événement en commande, sans effet de bord (testable).

export type Commande =
	| { type: 'suivant' }
	| { type: 'precedent' }
	| { type: 'ouvrir' }
	| { type: 'decider'; action: 'lu' | 'plus_tard' | 'pas_interesse' }
	| { type: 'annuler' }
	| { type: 'filtres' }
	| { type: 'recherche' }
	| { type: 'domaine'; rang: number }
	| { type: 'echap' };

export interface ContexteClavier {
	/** Cible de l'événement : champ de saisie, bouton, lien. */
	cible: { saisie: boolean; interactif: boolean; dansDetail: boolean };
	/** Une surcouche (recherche rapide) gère elle-même ses touches. */
	surcoucheOuverte: boolean;
}

export interface ToucheEvenement {
	key: string;
	ctrlKey: boolean;
	metaKey: boolean;
	altKey: boolean;
}

const DECISIONS = { l: 'lu', p: 'plus_tard', x: 'pas_interesse' } as const;

export function commandeDeTouche(e: ToucheEvenement, ctx: ContexteClavier): Commande | null {
	if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') return { type: 'recherche' };
	if (e.metaKey || e.ctrlKey || e.altKey || ctx.surcoucheOuverte) return null;
	if (e.key === '/' && !ctx.cible.saisie) return { type: 'recherche' };
	if (ctx.cible.saisie) return null;
	if (e.key === 'Escape') return { type: 'echap' };
	if (e.key === 'j' || (e.key === 'ArrowDown' && !ctx.cible.dansDetail)) return { type: 'suivant' };
	if (e.key === 'k' || (e.key === 'ArrowUp' && !ctx.cible.dansDetail)) return { type: 'precedent' };
	if (e.key === 'Enter') return ctx.cible.interactif ? null : { type: 'ouvrir' };
	if (e.key === 'f') return { type: 'filtres' };
	if (e.key === 'u') return { type: 'annuler' };
	if (e.key in DECISIONS)
		return { type: 'decider', action: DECISIONS[e.key as keyof typeof DECISIONS] };
	if (/^[0-5]$/.test(e.key)) return { type: 'domaine', rang: Number(e.key) };
	return null;
}

/** Décrit la cible d'un événement pour `commandeDeTouche`. */
export function decrireCible(cible: EventTarget | null): ContexteClavier['cible'] {
	const el = cible instanceof Element ? cible : null;
	return {
		saisie: Boolean(el?.closest('input, select, textarea, [contenteditable="true"]')),
		interactif: Boolean(el?.closest('button, a, summary')),
		dansDetail: Boolean(el?.closest('[data-detail]'))
	};
}
