import { afterEach, describe, expect, it, vi } from 'vitest';
import { fakeCookies } from './cookies.testutil';
import {
	MAX_SESSION_S,
	SESSION_TTL_S,
	createSession,
	destroySession,
	readSession,
	renewSession,
	sessionCookieName,
	sign,
	verify
} from './session';

const SECRET = 'a'.repeat(40);
const identity = { id: 7, oidcSub: 'sub-1', epoch: 2 };
const NAME = sessionCookieName(false);
const DAY_MS = 86_400_000;

afterEach(() => vi.useRealTimers());

/** Lit puis renouvelle comme le fait `handle`. */
function lire(cookies: ReturnType<typeof fakeCookies>['cookies'], secure = false) {
	const claims = readSession(cookies, SECRET, secure);
	if (claims) renewSession(cookies, claims, SECRET, secure);
	return claims;
}

describe('sign / verify', () => {
	it('relit une charge utile signée', () => {
		expect(verify(sign({ a: 1 }, SECRET), SECRET)).toEqual({ a: 1 });
	});

	it('refuse une charge falsifiée, une autre clé, un format invalide', () => {
		const [body, sig] = sign({ admin: false }, SECRET).split('.');
		const forged = Buffer.from(JSON.stringify({ admin: true })).toString('base64url');
		expect(verify(`${forged}.${sig}`, SECRET)).toBeNull();
		expect(verify(`${body}.${sig}`, 'b'.repeat(40))).toBeNull();
		expect(verify(`${body}.${sig}.x`, SECRET)).toBeNull();
		expect(verify('n-importe-quoi', SECRET)).toBeNull();
		expect(verify(undefined, SECRET)).toBeNull();
	});

	it('refuse de signer avec un secret trop court', () => {
		expect(() => sign({}, 'court')).toThrow('SESSION_SECRET');
	});
});

describe('session', () => {
	it('dure au plus 30 jours', () => {
		expect(MAX_SESSION_S).toBe(30 * 86_400);
	});

	it('pose un cookie HttpOnly, SameSite=Lax, chemin /, Secure en production', () => {
		const { cookies, options } = fakeCookies();
		createSession(cookies, identity, SECRET, true);
		expect(options.get(sessionCookieName(true))).toMatchObject({
			path: '/',
			httpOnly: true,
			sameSite: 'lax',
			secure: true,
			maxAge: SESSION_TTL_S
		});
		expect(readSession(cookies, SECRET, true)).toMatchObject(identity);
	});

	it("ne contient que l'identité et la génération, ni nom, ni rôle, ni jeton", () => {
		const { cookies, jar } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		expect(Object.keys(verify(jar.get(NAME), SECRET) ?? {}).sort()).toEqual(
			['epoch', 'exp', 'ia', 'id', 'oidcSub'].sort()
		);
	});

	it('rejette un cookie falsifié ou signé avec un autre secret', () => {
		const { cookies, jar } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		const [body, sig] = jar.get(NAME)!.split('.');
		const forged = Buffer.from(
			JSON.stringify({ ...JSON.parse(Buffer.from(body, 'base64url').toString()), id: 1 })
		).toString('base64url');
		jar.set(NAME, `${forged}.${sig}`);
		expect(readSession(cookies, SECRET, false)).toBeNull();
		jar.set(NAME, `${body}.${sig}`);
		expect(readSession(cookies, 'c'.repeat(40), false)).toBeNull();
	});

	it('expire après la durée de vie', () => {
		vi.useFakeTimers();
		const { cookies } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		vi.advanceTimersByTime((SESSION_TTL_S + 1) * 1000);
		expect(readSession(cookies, SECRET, false)).toBeNull();
	});

	it('se renouvelle de façon glissante, sans dépasser le maximum absolu', () => {
		vi.useFakeTimers();
		const { cookies, options } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		vi.advanceTimersByTime(2 * DAY_MS);
		expect(lire(cookies)).toMatchObject(identity);
		expect(options.get(NAME)?.maxAge).toBeGreaterThan(SESSION_TTL_S - 10);
		for (let i = 0; i < MAX_SESSION_S / 86_400 / 2; i++) {
			vi.advanceTimersByTime(2 * DAY_MS);
			lire(cookies);
		}
		expect(readSession(cookies, SECRET, false)).toBeNull();
	});

	it('ne renouvelle pas à chaque requête, ni sans validation', () => {
		const { cookies, options } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		options.clear();
		lire(cookies);
		expect(readSession(cookies, SECRET, false)).not.toBeNull();
		expect(options.size).toBe(0);
	});

	it('destroySession retire le cookie', () => {
		const { cookies } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		destroySession(cookies, false);
		expect(readSession(cookies, SECRET, false)).toBeNull();
	});
});
