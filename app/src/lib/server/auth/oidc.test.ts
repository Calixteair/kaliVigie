import { SignJWT, createLocalJWKSet, exportJWK, generateKeyPair } from 'jose';
import { beforeAll, describe, expect, it } from 'vitest';
import {
	buildLoginRequest,
	logoutUrl,
	parseDiscovery,
	pkceChallenge,
	verifyIdToken,
	type Discovery
} from './oidc';
import { createHash } from 'node:crypto';

const ISSUER = 'https://sso.test/realms/r';
const CLIENT = 'kalivigie';
const cfg = { issuer: ISSUER, clientId: CLIENT, clientSecret: 's', sessionSecret: 'x'.repeat(32) };
const disc: Discovery = {
	issuer: ISSUER,
	authorizationEndpoint: `${ISSUER}/protocol/openid-connect/auth`,
	tokenEndpoint: `${ISSUER}/protocol/openid-connect/token`,
	jwksUri: `${ISSUER}/protocol/openid-connect/certs`,
	endSessionEndpoint: `${ISSUER}/protocol/openid-connect/logout`
};

let privateKey: CryptoKey;
let keys: ReturnType<typeof createLocalJWKSet>;

beforeAll(async () => {
	const pair = await generateKeyPair('RS256');
	privateKey = pair.privateKey;
	keys = createLocalJWKSet({
		keys: [{ ...(await exportJWK(pair.publicKey)), alg: 'RS256', kid: 'k1' }]
	});
});

function token(
	over: {
		aud?: string;
		iss?: string;
		nonce?: string;
		exp?: string | number;
		iat?: number;
		claims?: Record<string, unknown>;
	} = {}
) {
	return new SignJWT({ nonce: over.nonce ?? 'n1', email: 'a@b.fr', name: 'Ada', ...over.claims })
		.setProtectedHeader({ alg: 'RS256', kid: 'k1' })
		.setSubject('sub-1')
		.setIssuer(over.iss ?? ISSUER)
		.setAudience(over.aud ?? CLIENT)
		.setIssuedAt(over.iat)
		.setExpirationTime(over.exp ?? '5m')
		.sign(privateKey);
}

const expected = { issuer: ISSUER, clientId: CLIENT, nonce: 'n1' };

describe('requête de connexion (PKCE, state, nonce)', () => {
	it('envoie un défi S256 correspondant au vérificateur, state et nonce', () => {
		const req = buildLoginRequest(disc, cfg, 'https://vigie.test/auth/callback');
		const q = new URL(req.url).searchParams;
		expect(req.url.startsWith(disc.authorizationEndpoint)).toBe(true);
		expect(q.get('response_type')).toBe('code');
		expect(q.get('code_challenge_method')).toBe('S256');
		expect(q.get('code_challenge')).toBe(
			createHash('sha256').update(req.verifier).digest('base64url')
		);
		expect(q.get('code_challenge')).toBe(pkceChallenge(req.verifier));
		expect(q.get('state')).toBe(req.state);
		expect(q.get('nonce')).toBe(req.nonce);
		expect(q.get('redirect_uri')).toBe('https://vigie.test/auth/callback');
		expect(q.get('scope')).toContain('openid');
		expect(q.get('client_id')).toBe(CLIENT);
		expect(req.verifier.length).toBeGreaterThanOrEqual(43);
	});

	it('génère des valeurs différentes à chaque demande', () => {
		const a = buildLoginRequest(disc, cfg, 'https://x/cb');
		const b = buildLoginRequest(disc, cfg, 'https://x/cb');
		expect([a.state, a.nonce, a.verifier]).not.toEqual([b.state, b.nonce, b.verifier]);
		expect(new Set([a.state, a.nonce, a.verifier]).size).toBe(3);
	});
});

describe('verifyIdToken', () => {
	it('accepte un jeton valide et en tire le profil', async () => {
		expect(await verifyIdToken(await token(), expected, keys)).toEqual({
			sub: 'sub-1',
			email: 'a@b.fr',
			name: 'Ada',
			roles: []
		});
	});

	it('rejette un mauvais aud', async () => {
		await expect(verifyIdToken(await token({ aud: 'autre' }), expected, keys)).rejects.toThrow();
	});

	it('rejette un jeton expiré', async () => {
		const past = Math.floor(Date.now() / 1000) - 3600;
		await expect(verifyIdToken(await token({ exp: past }), expected, keys)).rejects.toThrow();
	});

	it('rejette un mauvais nonce', async () => {
		await expect(verifyIdToken(await token({ nonce: 'rejoue' }), expected, keys)).rejects.toThrow(
			'nonce'
		);
	});

	it('rejette un mauvais émetteur', async () => {
		await expect(
			verifyIdToken(await token({ iss: 'https://evil.test' }), expected, keys)
		).rejects.toThrow();
	});

	it('rejette une signature faite avec une autre clé', async () => {
		const other = await generateKeyPair('RS256');
		const forged = await new SignJWT({ nonce: 'n1' })
			.setProtectedHeader({ alg: 'RS256', kid: 'k1' })
			.setSubject('sub-1')
			.setIssuer(ISSUER)
			.setAudience(CLIENT)
			.setExpirationTime('5m')
			.sign(other.privateKey);
		await expect(verifyIdToken(forged, expected, keys)).rejects.toThrow();
	});

	it('rejette un jeton sans nonce ou alg=none', async () => {
		const none = `${Buffer.from('{"alg":"none"}').toString('base64url')}.${Buffer.from(
			JSON.stringify({ sub: 's', iss: ISSUER, aud: CLIENT, nonce: 'n1', exp: 9999999999 })
		).toString('base64url')}.`;
		await expect(verifyIdToken(none, expected, keys)).rejects.toThrow();
	});
});

describe('découverte et déconnexion', () => {
	const doc = {
		issuer: ISSUER,
		authorization_endpoint: disc.authorizationEndpoint,
		token_endpoint: disc.tokenEndpoint,
		jwks_uri: disc.jwksUri,
		end_session_endpoint: disc.endSessionEndpoint
	};

	it('lit les points de terminaison', () => {
		expect(parseDiscovery(doc, ISSUER)).toEqual(disc);
	});

	it('refuse un émetteur différent ou une découverte incomplète', () => {
		expect(() => parseDiscovery({ ...doc, issuer: 'https://evil.test' }, ISSUER)).toThrow();
		expect(() => parseDiscovery({ ...doc, jwks_uri: undefined }, ISSUER)).toThrow('incomplète');
	});

	it("construit l'URL de déconnexion, ou null sans end_session_endpoint", () => {
		const url = logoutUrl(disc, cfg, 'https://vigie.test/');
		expect(new URL(url!).searchParams.get('post_logout_redirect_uri')).toBe('https://vigie.test/');
		expect(logoutUrl({ ...disc, endSessionEndpoint: null }, cfg, 'https://vigie.test/')).toBeNull();
	});
});

describe('rôles, azp et iat du jeton d’identité', () => {
	it('lit les rôles du client dans resource_access', async () => {
		const claims = {
			resource_access: {
				kalivigie: { roles: ['utilisateur', 'admin', 3] },
				autre: { roles: ['x'] }
			}
		};
		const profile = await verifyIdToken(await token({ claims }), expected, keys);
		expect(profile.roles).toEqual(['utilisateur', 'admin']);
	});

	it.each([undefined, 'texte', { kalivigie: 'x' }, { kalivigie: { roles: 'admin' } }])(
		'ignore un resource_access inattendu (%j)',
		async (resource_access) => {
			const profile = await verifyIdToken(
				await token({ claims: { resource_access } }),
				expected,
				keys
			);
			expect(profile.roles).toEqual([]);
		}
	);

	it('refuse un azp différent du client, accepte le bon ou son absence', async () => {
		await expect(
			verifyIdToken(await token({ claims: { azp: 'autre' } }), expected, keys)
		).rejects.toThrow('azp');
		await expect(
			verifyIdToken(await token({ claims: { azp: CLIENT } }), expected, keys)
		).resolves.toBeDefined();
	});

	it('refuse un iat dans le futur, tolère une minute d’écart', async () => {
		const now = Math.floor(Date.now() / 1000);
		await expect(verifyIdToken(await token({ iat: now + 600 }), expected, keys)).rejects.toThrow(
			'iat'
		);
		await expect(
			verifyIdToken(await token({ iat: now + 30 }), expected, keys)
		).resolves.toBeDefined();
	});

	it('logoutUrl envoie id_token_hint seulement quand il existe', () => {
		const avec = new URL(logoutUrl(disc, cfg, 'https://vigie.test/', 'jeton')!).searchParams;
		expect(avec.get('id_token_hint')).toBe('jeton');
		const sans = new URL(logoutUrl(disc, cfg, 'https://vigie.test/')!).searchParams;
		expect(sans.has('id_token_hint')).toBe(false);
	});
});
