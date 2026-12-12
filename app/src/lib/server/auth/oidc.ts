import { createHash } from 'node:crypto';
import { createRemoteJWKSet, jwtVerify, type JWTPayload, type JWTVerifyGetKey } from 'jose';
import type { KeycloakConfig } from '../env';
import { randomToken } from './session';

// Flux OIDC « authorization code » avec PKCE (S256), `state` et `nonce` contre Keycloak.
// Le jeton d'identité est vérifié (signature JWKS, iss, aud, azp, exp, iat, nonce). Seul ce jeton
// est gardé (cookie signé de courte durée, pour `id_token_hint` à la déconnexion) ; l'accès et le
// rafraîchissement ne sont jamais demandés ni conservés.

export interface Discovery {
	issuer: string;
	authorizationEndpoint: string;
	tokenEndpoint: string;
	jwksUri: string;
	/** Absent si l'émetteur ne propose pas la déconnexion. */
	endSessionEndpoint: string | null;
}

export interface OidcProfile {
	sub: string;
	email: string;
	name: string;
	/** Rôles du client (`resource_access.<client>.roles` du jeton d'identité). */
	roles: string[];
}

/** Profil vérifié et jeton d'identité d'origine. */
export interface Identity {
	profile: OidcProfile;
	idToken: string;
}

/** Écart d'horloge toléré avec Keycloak pour `iat`. */
const CLOCK_SKEW_S = 60;

export interface LoginRequest {
	url: string;
	state: string;
	nonce: string;
	verifier: string;
}

const ALGORITHMS = ['RS256', 'PS256', 'ES256'];
const DISCOVERY_TTL_MS = 60 * 60 * 1000;
const HTTP_TIMEOUT_MS = 10_000;

const discoveryCache = new Map<string, { at: number; value: Discovery }>();
const jwksCache = new Map<string, JWTVerifyGetKey>();

const text = (v: unknown): string => (typeof v === 'string' ? v : '');

export const pkceChallenge = (verifier: string): string =>
	createHash('sha256').update(verifier).digest('base64url');

/** Vide les caches (tests). */
export function resetOidcCaches(): void {
	discoveryCache.clear();
	jwksCache.clear();
}

async function fetchJson(url: string, init?: RequestInit): Promise<Record<string, unknown>> {
	const res = await fetch(url, { ...init, signal: AbortSignal.timeout(HTTP_TIMEOUT_MS) });
	if (!res.ok) throw new Error(`Keycloak a répondu ${res.status} sur ${new URL(url).pathname}`);
	return (await res.json()) as Record<string, unknown>;
}

export function parseDiscovery(doc: Record<string, unknown>, issuer: string): Discovery {
	if (text(doc.issuer) !== issuer)
		throw new Error("L'émetteur annoncé ne correspond pas à KEYCLOAK_ISSUER");
	const authorizationEndpoint = text(doc.authorization_endpoint);
	const tokenEndpoint = text(doc.token_endpoint);
	const jwksUri = text(doc.jwks_uri);
	if (!authorizationEndpoint || !tokenEndpoint || !jwksUri) {
		throw new Error('Découverte OIDC incomplète');
	}
	return {
		issuer,
		authorizationEndpoint,
		tokenEndpoint,
		jwksUri,
		endSessionEndpoint: text(doc.end_session_endpoint) || null
	};
}

/** Document de découverte, mis en cache une heure par émetteur. */
export async function getDiscovery(issuer: string): Promise<Discovery> {
	const cached = discoveryCache.get(issuer);
	if (cached && Date.now() - cached.at < DISCOVERY_TTL_MS) return cached.value;
	const doc = await fetchJson(`${issuer}/.well-known/openid-configuration`);
	const value = parseDiscovery(doc, issuer);
	discoveryCache.set(issuer, { at: Date.now(), value });
	return value;
}

function remoteKeys(jwksUri: string): JWTVerifyGetKey {
	let keys = jwksCache.get(jwksUri);
	if (!keys) {
		keys = createRemoteJWKSet(new URL(jwksUri), { timeoutDuration: HTTP_TIMEOUT_MS });
		jwksCache.set(jwksUri, keys);
	}
	return keys;
}

export function buildLoginRequest(
	disc: Discovery,
	cfg: KeycloakConfig,
	redirectUri: string
): LoginRequest {
	const state = randomToken(16);
	const nonce = randomToken(16);
	const verifier = randomToken(48);
	const params = new URLSearchParams({
		response_type: 'code',
		client_id: cfg.clientId,
		redirect_uri: redirectUri,
		scope: 'openid profile email',
		state,
		nonce,
		code_challenge: pkceChallenge(verifier),
		code_challenge_method: 'S256'
	});
	return { url: `${disc.authorizationEndpoint}?${params}`, state, nonce, verifier };
}

/** Vérifie signature, iss, aud et exp du jeton d'identité, puis le nonce du flux. */
export async function verifyIdToken(
	idToken: string,
	expected: { issuer: string; clientId: string; nonce: string },
	keys: JWTVerifyGetKey
): Promise<OidcProfile> {
	const { payload } = await jwtVerify(idToken, keys, {
		issuer: expected.issuer,
		audience: expected.clientId,
		algorithms: ALGORITHMS,
		requiredClaims: ['exp', 'sub', 'nonce']
	});
	if (payload.nonce !== expected.nonce) throw new Error('nonce invalide');
	if (payload.azp !== undefined && payload.azp !== expected.clientId)
		throw new Error('azp invalide');
	if (typeof payload.iat === 'number' && payload.iat > Date.now() / 1000 + CLOCK_SKEW_S) {
		throw new Error('iat dans le futur');
	}
	return toProfile(payload, expected.clientId);
}

/** Rôles du client dans `resource_access`, ignorant tout ce qui n'est pas une liste de chaînes. */
export function rolesDuClient(claims: JWTPayload, clientId: string): string[] {
	const access = claims.resource_access;
	if (typeof access !== 'object' || access === null) return [];
	const entry = (access as Record<string, unknown>)[clientId];
	const roles =
		typeof entry === 'object' && entry !== null ? (entry as { roles?: unknown }).roles : [];
	return Array.isArray(roles) ? roles.filter((r): r is string => typeof r === 'string') : [];
}

function toProfile(claims: JWTPayload, clientId: string): OidcProfile {
	const email = text(claims.email);
	const name =
		text(claims.name) || text(claims.given_name) || text(claims.preferred_username) || email;
	return { sub: text(claims.sub), email, name, roles: rolesDuClient(claims, clientId) };
}

/** Échange le code contre le jeton d'identité (secret client en POST), puis le vérifie. */
export async function exchangeCode(
	code: string,
	flow: { verifier: string; nonce: string },
	cfg: KeycloakConfig,
	redirectUri: string
): Promise<Identity> {
	const disc = await getDiscovery(cfg.issuer);
	const tokens = await fetchJson(disc.tokenEndpoint, {
		method: 'POST',
		body: new URLSearchParams({
			grant_type: 'authorization_code',
			code,
			redirect_uri: redirectUri,
			client_id: cfg.clientId,
			client_secret: cfg.clientSecret,
			code_verifier: flow.verifier
		})
	});
	const idToken = text(tokens.id_token);
	if (!idToken) throw new Error("Keycloak n'a pas renvoyé de jeton d'identité");
	const expected = { issuer: cfg.issuer, clientId: cfg.clientId, nonce: flow.nonce };
	return { profile: await verifyIdToken(idToken, expected, remoteKeys(disc.jwksUri)), idToken };
}

/** URL de déconnexion Keycloak, ou null si l'émetteur ne la propose pas. */
export function logoutUrl(
	disc: Discovery,
	cfg: KeycloakConfig,
	returnTo: string,
	idTokenHint: string | null = null
): string | null {
	if (!disc.endSessionEndpoint) return null;
	const params = new URLSearchParams({
		client_id: cfg.clientId,
		post_logout_redirect_uri: returnTo
	});
	if (idTokenHint) params.set('id_token_hint', idTokenHint);
	return `${disc.endSessionEndpoint}?${params}`;
}
