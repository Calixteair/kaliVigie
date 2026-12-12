import type postgres from 'postgres';
import type { Sql } from '#lib/server/db';

export type { Sql };
export type Fragment = postgres.Fragment;

/** Entrée refusée : le message est destiné à l'utilisateur (code HTTP 400 dans les routes). */
export class ErreurValidation extends Error {}

export const PAGE_TAILLE = 50;
export const RECHERCHE_MAX = 20;

export function iso(date: Date): string {
	return date.toISOString();
}

export function entierPositif(valeur: unknown): number | null {
	const texte = typeof valeur === 'string' ? valeur.trim() : '';
	if (!/^[1-9]\d{0,14}$/.test(texte)) return null;
	return Number(texte);
}

/** Code SQLSTATE d'une erreur Postgres (`23505`...), ou null pour toute autre erreur. */
export function codeSql(err: unknown): string | null {
	if (typeof err !== 'object' || err === null || !('code' in err)) return null;
	return typeof err.code === 'string' ? err.code : null;
}

/** Nom et SQLSTATE d'une erreur, sans son message (il peut citer des données ou des termes cherchés). */
export const resumeErreur = (err: unknown): string =>
	`${err instanceof Error ? err.name : typeof err} ${codeSql(err) ?? '-'}`;
