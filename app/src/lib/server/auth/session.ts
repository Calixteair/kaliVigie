import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import type { Cookies } from '@sveltejs/kit';

// Cookies signés (HMAC-SHA256 avec SESSION_SECRET), sans état côté serveur : la session et l'état
// transitoire du flux OIDC. Aucun jeton Keycloak n'y est stocké.

/** Utilisateur de la requête (`locals.user`), relu en base : nom, rôle et révocation y sont à jour. */
export interface SessionUser {
	id: number;
	oidcSub: string;
	nom: string;
	/** Rôle client Keycloak « admin » : inventaire global modifiable. */
	admin: boolean;
}

/** Ce que prouve le cookie de session : l'identité et la génération (`epoch`), rien d'autre. */
export interface SessionIdentity {
	id: number;
	oidcSub: string;
	/** `users.session_epoch` à la connexion : une valeur périmée invalide la session. */
	epoch: number;
}

/** Contenu du cookie de session ; les dates sont en secondes Unix. */
export interface SessionClaims extends SessionIdentity {
	/** Début de la connexion : la session glissante ne dépasse jamais MAX_SESSION_S après. */
	ia: number;
	exp: number;
}

const DAY_S = 86_400;
export const SESSION_TTL_S = 14 * DAY_S;
export const MAX_SESSION_S = 30 * DAY_S;
/** Le cookie n'est réémis qu'une fois par jour, pas à chaque requête. */
const RENEW_AFTER_S = DAY_S;

export const randomToken = (bytes = 32): string => randomBytes(bytes).toString('base64url');
export const nowS = (): number => Math.floor(Date.now() / 1000);

/** `__Host-` en production (HTTPS, chemin /, sans domaine) : un sous-domaine ne peut pas le poser. */
export const cookieName = (base: string, secure: boolean): string =>
	secure ? `__Host-${base}` : base;
export const sessionCookieName = (secure: boolean): string => cookieName('kv_session', secure);

const mac = (body: string, secret: string): Buffer =>
	createHmac('sha256', secret).update(body).digest();

function requireSecret(secret: string): void {
	if (secret.length < 32) throw new Error('SESSION_SECRET absent ou trop court');
}

export function sign(payload: object, secret: string): string {
	requireSecret(secret);
	const body = Buffer.from(JSON.stringify(payload)).toString('base64url');
	return `${body}.${mac(body, secret).toString('base64url')}`;
}

/** Charge utile d'un cookie signé, ou null s'il est mal formé ou falsifié (comparaison à temps constant). */
export function verify(value: string | undefined, secret: string): Record<string, unknown> | null {
	if (!value || secret.length < 32) return null;
	const [body, signature, extra] = value.split('.');
	if (!body || !signature || extra !== undefined) return null;
	const given = Buffer.from(signature, 'base64url');
	const expected = mac(body, secret);
	if (given.length !== expected.length || !timingSafeEqual(given, expected)) return null;
	try {
		const parsed: unknown = JSON.parse(Buffer.from(body, 'base64url').toString('utf8'));
		return typeof parsed === 'object' && parsed !== null
			? (parsed as Record<string, unknown>)
			: null;
	} catch {
		return null;
	}
}

function toClaims(raw: Record<string, unknown> | null): SessionClaims | null {
	if (!raw) return null;
	const { id, oidcSub, epoch, ia, exp } = raw;
	if (!Number.isSafeInteger(id) || !Number.isSafeInteger(epoch) || typeof oidcSub !== 'string') {
		return null;
	}
	if (typeof ia !== 'number' || typeof exp !== 'number') return null;
	return { id: id as number, oidcSub, epoch: epoch as number, ia, exp };
}

export const cookieOptions = (secure: boolean, maxAge: number) =>
	({ path: '/', httpOnly: true, sameSite: 'lax', secure, maxAge }) as const;

function writeSession(cookies: Cookies, c: SessionClaims, secret: string, secure: boolean): void {
	const maxAge = c.exp - nowS();
	cookies.set(sessionCookieName(secure), sign(c, secret), cookieOptions(secure, maxAge));
}

export function createSession(
	cookies: Cookies,
	identity: SessionIdentity,
	secret: string,
	secure: boolean
): void {
	const now = nowS();
	writeSession(cookies, { ...identity, ia: now, exp: now + SESSION_TTL_S }, secret, secure);
}

/** Contenu du cookie de session, ou null (absent, falsifié, expiré). La génération reste à vérifier en base. */
export function readSession(
	cookies: Cookies,
	secret: string,
	secure: boolean
): SessionClaims | null {
	const c = toClaims(verify(cookies.get(sessionCookieName(secure)), secret));
	const now = nowS();
	return c && c.exp > now && now - c.ia < MAX_SESSION_S ? c : null;
}

/** Session glissante : réémet le cookie au plus une fois par jour, sans dépasser MAX_SESSION_S. */
export function renewSession(
	cookies: Cookies,
	c: SessionClaims,
	secret: string,
	secure: boolean
): void {
	const now = nowS();
	if (c.exp - now >= SESSION_TTL_S - RENEW_AFTER_S) return;
	writeSession(
		cookies,
		{ ...c, exp: Math.min(now + SESSION_TTL_S, c.ia + MAX_SESSION_S) },
		secret,
		secure
	);
}

export function destroySession(cookies: Cookies, secure: boolean): void {
	cookies.delete(sessionCookieName(secure), { path: '/' });
}
