import { describe, expect, it } from 'vitest';
import { decide, isPublic, requireAdmin, safeRetour, ErreurInterdit, loginUrl } from './guard';

const url = (path: string) => new URL(path, 'https://vigie.test');

describe('routes publiques', () => {
	it.each([
		'/healthz',
		'/auth/login',
		'/auth/callback',
		'/_app/immutable/x.js',
		'/_app/version.json',
		'/_app/env.js',
		'/manifest.webmanifest',
		'/service-worker.js',
		'/icons/192.png'
	])('%s est publique', (path) => expect(isPublic(path)).toBe(true));

	it.each([
		'/',
		'/reglages',
		'/api/recherche',
		'/authx',
		'/healthzz',
		'/auth-secret',
		'/_app',
		'/_app/',
		'/_app/data.json',
		'/_app/immutablex',
		'/_app/version.json/x'
	])('%s est privée', (path) => expect(isPublic(path)).toBe(false));
});

describe('decide', () => {
	it('laisse passer une session ou une route publique', () => {
		expect(decide(url('/reglages'), true)).toEqual({ kind: 'allow' });
		expect(decide(url('/healthz'), false)).toEqual({ kind: 'allow' });
	});

	it('redirige une page vers la connexion avec le chemin de retour', () => {
		expect(decide(url('/?s=12&d=cyber'), false)).toEqual({
			kind: 'redirect',
			to: `/auth/login?retour=${encodeURIComponent('/?s=12&d=cyber')}`
		});
	});

	it('renvoie 401 pour /api sans session', () => {
		expect(decide(url('/api/sujets/3'), false)).toEqual({ kind: 'unauthorized' });
	});
});

describe('safeRetour', () => {
	it('garde un chemin relatif avec sa requête', () => {
		expect(safeRetour('/reglages?x=1#a')).toBe('/reglages?x=1');
	});

	it.each([
		'//evil.com',
		'///evil.com',
		'https://evil.com',
		'/\\evil.com',
		'/\t/evil.com',
		'/.//evil.com',
		'/..//evil.com',
		'/%2e//evil.com',
		'/%2E%2e//evil.com',
		'/x/..//evil.com',
		'/x/%2e%2e//evil.com',
		'/x/../\\evil.com',
		'javascript:alert(1)',
		'evil.com',
		'',
		null,
		undefined
	])('refuse %j', (value) => expect(safeRetour(value)).toBe('/'));
});

describe('safeRetour : actions SvelteKit et sortie', () => {
	it('retire les clés qui commencent par /', () => {
		expect(safeRetour('/?/trier&d=cyber&s=3')).toBe('/?d=cyber&s=3');
		expect(safeRetour('/reglages?/inventaireAjouter')).toBe('/reglages');
		expect(safeRetour('/?s=3&/annuler=1')).toBe('/?s=3');
	});

	it('garde la requête telle quelle sans action', () => {
		expect(safeRetour('/?d=cyber,ia&q=a%20b')).toBe('/?d=cyber,ia&q=a%20b');
	});

	it('loginUrl applique le même nettoyage', () => {
		expect(loginUrl('/', '?/trier&d=cyber')).toBe(
			`/auth/login?retour=${encodeURIComponent('/?d=cyber')}`
		);
		expect(loginUrl('//evil.com', '')).toBe(`/auth/login?retour=%2F`);
	});

	it('ne renvoie jamais autre chose qu’un chemin à un seul /', () => {
		for (const v of ['/a//b', '/a/./b', '/%2f/x', '/?x=//evil.com', '/a%5Cb'])
			expect(safeRetour(v)).toMatch(/^\/(?!\/)[^\\]*$/);
	});
});

describe('requireAdmin', () => {
	const locals = (admin: boolean) =>
		({ user: { id: 1, oidcSub: 's', nom: 'n', admin } }) as App.Locals;

	it('laisse passer un admin, refuse un simple utilisateur', () => {
		expect(requireAdmin(locals(true)).id).toBe(1);
		expect(() => requireAdmin(locals(false))).toThrow(ErreurInterdit);
	});
});
