// Seuils d'importance des niveaux « important » et « majeur » : mêmes variables que le worker.

export interface Seuils {
	important: number;
	majeur: number;
}

export const SEUIL_IMPORTANT_DEFAUT = 0.4;
export const SEUIL_MAJEUR_DEFAUT = 0.7;

function lire(brut: string | undefined, defaut: number): number {
	if (brut === undefined || brut.trim() === '') return defaut;
	const valeur = Number(brut);
	return Number.isFinite(valeur) && valeur >= 0 && valeur <= 1 ? valeur : defaut;
}

/** Relus à chaque appel : rien n'est évalué pendant le build. */
export function lireSeuils(env: Record<string, string | undefined> = process.env): Seuils {
	return {
		important: lire(env.SEUIL_IMPORTANT, SEUIL_IMPORTANT_DEFAUT),
		majeur: lire(env.SEUIL_MAJEUR, SEUIL_MAJEUR_DEFAUT)
	};
}
