import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeCookies } from '#lib/server/auth/cookies.testutil';
import { createSession } from '#lib/server/auth/session';

const SECRET = 's'.repeat(40);
const config = {
	keycloak: { sessionSecret: SECRET, issuer: 'https://sso.test/realms/r' },
	devAuthBypass: false,
	production: false
};
vi.mock('#lib/server/env', () => ({
	getConfig: () => config,
	HOTES_LOCAUX: ['localhost', '127.0.0.1']
}));
vi.mock('#lib/server/db', () => ({ getSql: () => ({}) }));
const getDevUser = vi.fn();
const chargerSession = vi.fn();
vi.mock('#lib/server/auth/users', () => ({
	getDevUser: () => getDevUser(),
	chargerSession: (_sql: unknown, identity: unknown) => chargerSession(identity)
}));

const { handle } = await import('./hooks.server');

const user = { id: 3, oidcSub: 'sub', nom: 'Ada', admin: false };
const identity = { id: 3, oidcSub: 'sub', epoch: 1 };

async function run(path: string, cookies = fakeCookies().cookies, host = 'https://vigie.test') {
	const event = { url: new URL(path, host), cookies, locals: {} } as never;
	const resolve = vi.fn().mockResolvedValue(new Response('ok'));
	const response = await Promise.resolve(handle({ event, resolve } as never)).catch(
		(thrown: { status?: number }) => thrown
	);
	return {
		response: response as Response,
		resolve,
		locals: (event as { locals: App.Locals }).locals
	};
}

beforeEach(() => {
	config.devAuthBypass = false;
	getDevUser
		.mockReset()
		.mockResolvedValue({ id: 1, oidcSub: 'dev-local', nom: 'dev', admin: true });
	chargerSession.mockReset().mockResolvedValue(user);
});

describe('garde', () => {
	it('redirige une page privée sans session, avec retour sûr', async () => {
		const { response, resolve } = await run('/reglages?x=1');
		expect(response.status).toBe(303);
		expect(response.headers.get('location')).toBe(
			`/auth/login?retour=${encodeURIComponent('/reglages?x=1')}`
		);
		expect(resolve).not.toHaveBeenCalled();
	});

	it('renvoie 401 sur /api sans session', async () => {
		expect((await run('/api/recherche?q=a')).response.status).toBe(401);
	});

	it('laisse passer /healthz et /auth/* sans session', async () => {
		expect((await run('/healthz')).resolve).toHaveBeenCalled();
		expect((await run('/auth/login')).resolve).toHaveBeenCalled();
	});

	it('refuse /_app/ hors immutable, version.json et env.js', async () => {
		expect((await run('/_app/immutable/a.js')).resolve).toHaveBeenCalled();
		expect((await run('/_app/data.json')).response.status).toBe(303);
	});

	it('laisse passer avec une session valide et renseigne locals.user', async () => {
		const { cookies } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		const { response, locals } = await run('/', cookies);
		expect(response.status).toBe(200);
		expect(chargerSession).toHaveBeenCalledWith(expect.objectContaining(identity));
		expect(locals.user).toEqual(user);
	});

	it('refuse une session révoquée (génération périmée ou utilisateur supprimé)', async () => {
		chargerSession.mockResolvedValue(null);
		const { cookies } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		const { response, locals } = await run('/reglages', cookies);
		expect(response.status).toBe(303);
		expect(locals.user).toBeNull();
	});

	it('un chemin au retour malveillant ne sort pas du site', async () => {
		for (const path of ['https://vigie.test//evil.com/x', 'https://vigie.test/.//evil.com']) {
			const { response } = await run(path);
			expect(response.headers.get('location')).toContain('retour=%2F');
		}
	});
});

describe('en-têtes', () => {
	it('toute réponse porte les en-têtes de sécurité, et no-store avec une session', async () => {
		const sans = (await run('/healthz')).response.headers;
		expect(sans.get('x-frame-options')).toBe('DENY');
		expect(sans.get('cache-control')).toBeNull();
		const { cookies } = fakeCookies();
		createSession(cookies, identity, SECRET, false);
		expect((await run('/', cookies)).response.headers.get('cache-control')).toBe(
			'private, no-store'
		);
		expect((await run('/reglages')).response.headers.get('x-content-type-options')).toBe('nosniff');
	});
});

describe('DEV_AUTH_BYPASS', () => {
	it('connecte l’utilisateur local de dev, administrateur', async () => {
		config.devAuthBypass = true;
		const { response, locals } = await run('/reglages', undefined, 'http://localhost:3010');
		expect(response.status).toBe(200);
		expect(locals.user).toMatchObject({ oidcSub: 'dev-local', admin: true });
	});

	it('est refusé sur un hôte qui n’est pas local', async () => {
		config.devAuthBypass = true;
		expect((await run('/reglages')).response).toMatchObject({ status: 403 });
	});
});
