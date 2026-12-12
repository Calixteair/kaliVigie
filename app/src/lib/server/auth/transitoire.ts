import type { Cookies } from '@sveltejs/kit';
import { cookieName, cookieOptions, nowS, sign, verify } from './session';

// Cookies signés de courte durée : l'état de chaque flux OIDC en cours (un cookie par `state`, donc
// deux onglets de connexion en parallèle ne s'écrasent pas) et le jeton d'identité, gardé seulement
// pour `id_token_hint` à la déconnexion Keycloak.

export interface FlowState {
	state: string;
	nonce: string;
	verifier: string;
	/** Chemin relatif où revenir après la connexion. */
	retour: string;
}

const FLOW_TTL_S = 10 * 60;
const ID_TOKEN_TTL_S = 60 * 60;
/** Flux simultanés au plus : le plus ancien est abandonné au-delà. */
export const MAX_FLOWS = 5;
const FLOW_PREFIX = 'kv_oidc_';
const STATE_FORMAT = /^[A-Za-z0-9_-]{16,64}$/;

const flowCookieName = (state: string, secure: boolean): string =>
	cookieName(`${FLOW_PREFIX}${state}`, secure);
const idTokenCookieName = (secure: boolean): string => cookieName('kv_idt', secure);

/** Flux en cours (nom du cookie et échéance), du plus ancien au plus récent. */
function flowsEnCours(cookies: Cookies, secret: string, secure: boolean) {
	const prefix = cookieName(FLOW_PREFIX, secure);
	return cookies
		.getAll()
		.filter((c) => c.name.startsWith(prefix))
		.map((c) => ({ name: c.name, exp: Number(verify(c.value, secret)?.exp ?? 0) }))
		.sort((a, b) => a.exp - b.exp);
}

export function saveFlow(cookies: Cookies, flow: FlowState, secret: string, secure: boolean): void {
	const now = nowS();
	const tous = flowsEnCours(cookies, secret, secure);
	const gardes = tous.filter((f) => f.exp > now).slice(-(MAX_FLOWS - 1));
	for (const f of tous) if (!gardes.includes(f)) cookies.delete(f.name, { path: '/' });
	const payload = { ...flow, exp: now + FLOW_TTL_S };
	cookies.set(
		flowCookieName(flow.state, secure),
		sign(payload, secret),
		cookieOptions(secure, FLOW_TTL_S)
	);
}

/** Lit puis supprime l'état du flux de ce `state` : un état ne sert qu'une fois. */
export function takeFlow(
	cookies: Cookies,
	state: string | null,
	secret: string,
	secure: boolean
): FlowState | null {
	if (!state || !STATE_FORMAT.test(state)) return null;
	const name = flowCookieName(state, secure);
	const raw = verify(cookies.get(name), secret);
	cookies.delete(name, { path: '/' });
	if (!raw || typeof raw.exp !== 'number' || raw.exp <= nowS()) return null;
	const { nonce, verifier, retour } = raw;
	if (raw.state !== state || [nonce, verifier, retour].some((v) => typeof v !== 'string')) {
		return null;
	}
	return { state, nonce, verifier, retour } as FlowState;
}

export function saveIdToken(cookies: Cookies, idToken: string, secret: string, secure: boolean) {
	const payload = { t: idToken, exp: nowS() + ID_TOKEN_TTL_S };
	cookies.set(
		idTokenCookieName(secure),
		sign(payload, secret),
		cookieOptions(secure, ID_TOKEN_TTL_S)
	);
}

/** Jeton d'identité gardé pour `id_token_hint`, ou null (absent, falsifié, périmé). */
export function readIdToken(cookies: Cookies, secret: string, secure: boolean): string | null {
	const raw = verify(cookies.get(idTokenCookieName(secure)), secret);
	return raw && typeof raw.t === 'string' && Number(raw.exp) > nowS() ? raw.t : null;
}

export function destroyIdToken(cookies: Cookies, secure: boolean): void {
	cookies.delete(idTokenCookieName(secure), { path: '/' });
}
