import type { SessionUser } from './session';

// Quelles routes exigent une session, et où renvoyer l'utilisateur après connexion.

/** Racines servies sans session ; chacune ouvre le chemin exact et ses sous-chemins. */
const PUBLIC_ROOTS = ['/healthz', '/auth', '/_app/immutable', '/icons', '/fonts'];

/** Fichiers servis sans session, sans sous-chemin. */
const PUBLIC_FILES = [
	'/_app/version.json',
	'/_app/env.js',
	'/manifest.webmanifest',
	'/service-worker.js',
	'/favicon.ico',
	'/favicon.svg'
];

export const isPublic = (path: string): boolean =>
	PUBLIC_FILES.includes(path) ||
	PUBLIC_ROOTS.some((root) => path === root || path.startsWith(`${root}/`));

export const isApi = (path: string): boolean => path === '/api' || path.startsWith('/api/');

// eslint-disable-next-line no-control-regex
const CONTROLE = /[\u0000-\u001f\u007f]/;

/** Un seul `/` initial, ni `\` ni caractère de contrôle : le navigateur ne peut pas y lire un autre site. */
const estCheminLocal = (v: string): boolean =>
	v.startsWith('/') && !v.startsWith('//') && !v.includes('\\') && !CONTROLE.test(v);

/** Requête sans les clés qui commencent par `/` : ce sont des actions SvelteKit (`?/trier`). */
function sansActions(url: URL): string {
	const gardees = [...url.searchParams].filter(([cle]) => !cle.startsWith('/'));
	if (gardees.length === [...url.searchParams].length) return url.search;
	return gardees.length ? `?${new URLSearchParams(gardees)}` : '';
}

/**
 * Chemin de retour sûr : relatif à l'application seulement. Refuse `//evil.com`, `/\evil.com`,
 * `https://evil.com`, les caractères de contrôle, et toute résolution hors de l'origine ; la sortie
 * est revalidée (la normalisation de `/.//evil.com` ou `/x/..//evil.com` donne `//evil.com`).
 * Les actions de formulaire (`?/trier`) sont retirées.
 */
export function safeRetour(value: string | null | undefined): string {
	if (!value || !estCheminLocal(value)) return '/';
	try {
		const base = 'http://app.invalid';
		const url = new URL(value, base);
		const sortie = url.pathname + sansActions(url);
		return url.origin === base && estCheminLocal(sortie) ? sortie : '/';
	} catch {
		return '/';
	}
}

export const loginUrl = (path: string, search: string): string =>
	`/auth/login?retour=${encodeURIComponent(safeRetour(path + search))}`;

export type Verdict =
	{ kind: 'allow' } | { kind: 'redirect'; to: string } | { kind: 'unauthorized' };

/** Décision d'accès : une page sans session va à la connexion, une route /api reçoit 401. */
export function decide(url: URL, authenticated: boolean): Verdict {
	if (authenticated || isPublic(url.pathname)) return { kind: 'allow' };
	if (isApi(url.pathname)) return { kind: 'unauthorized' };
	return { kind: 'redirect', to: loginUrl(url.pathname, url.search) };
}

/** Utilisateur d'une route protégée : le hook garantit sa présence hors routes publiques. */
export function requireUser(locals: App.Locals): SessionUser {
	if (!locals.user) throw new Error('Route protégée appelée sans session');
	return locals.user;
}

/** Action réservée aux administrateurs (rôle client `admin`), refusée à un simple utilisateur. */
export class ErreurInterdit extends Error {}

export function requireAdmin(locals: App.Locals): SessionUser {
	const user = requireUser(locals);
	if (!user.admin) throw new ErreurInterdit('Réservé aux administrateurs.');
	return user;
}
