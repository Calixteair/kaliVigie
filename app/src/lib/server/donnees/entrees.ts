// Lecture stricte des entrées de formulaire et d'URL : identifiants entiers, listes fermées, longueurs bornées.
import { entierPositif, ErreurValidation } from './commun';

export const TEXTE_MAX = 2000;

export function identifiant(valeur: unknown, nom: string): number {
	const n = entierPositif(valeur);
	if (n === null) throw new ErreurValidation(`Identifiant invalide : ${nom}.`);
	return n;
}

export function parmi<T extends string>(valeur: unknown, permis: readonly T[], nom: string): T {
	const trouve = permis.find((p) => p === valeur);
	if (trouve === undefined) throw new ErreurValidation(`Valeur invalide : ${nom}.`);
	return trouve;
}

export function texte(valeur: unknown, nom: string, max = TEXTE_MAX): string {
	if (typeof valeur !== 'string' || valeur.length > max) {
		throw new ErreurValidation(`Texte invalide : ${nom}.`);
	}
	return valeur;
}

export function booleen(valeur: unknown): boolean {
	return valeur === '1' || valeur === 'true' || valeur === 'on';
}

/** Page demandée (1 par défaut), bornée pour éviter un décalage absurde. */
export function numeroPage(valeur: string | null): number {
	const n = entierPositif(valeur ?? '');
	return n === null ? 1 : Math.min(n, 10000);
}

export function jsonFiltres(valeur: unknown): unknown {
	try {
		return JSON.parse(texte(valeur, 'filtres', 5000));
	} catch {
		throw new ErreurValidation('Filtres invalides.');
	}
}
