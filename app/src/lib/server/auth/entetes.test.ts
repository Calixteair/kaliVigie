import { describe, expect, it } from 'vitest';
import { appliquerEntetes, cspAvecKeycloak, origineDe } from './entetes';

const ISSUER = 'https://sso.test/realms/r';
const CSP =
	"default-src 'self'; script-src 'self' 'nonce-abc'; form-action 'self'; base-uri 'self'";

describe('en-têtes de sécurité', () => {
	it('pose les en-têtes fixes et empêche la mise en cache avec une session', () => {
		const h = appliquerEntetes(new Response('x'), true, ISSUER).headers;
		expect(h.get('x-content-type-options')).toBe('nosniff');
		expect(h.get('referrer-policy')).toBe('same-origin');
		expect(h.get('x-frame-options')).toBe('DENY');
		expect(h.get('permissions-policy')).toContain('camera=()');
		expect(h.get('cache-control')).toBe('private, no-store');
	});

	it('ne force pas Cache-Control sans session', () => {
		const res = new Response('x', { headers: { 'cache-control': 'public, max-age=60' } });
		expect(appliquerEntetes(res, false, ISSUER).headers.get('cache-control')).toBe(
			'public, max-age=60'
		);
	});

	it("ajoute l'origine de Keycloak à form-action de la CSP de SvelteKit", () => {
		const res = new Response('x', { headers: { 'content-security-policy': CSP } });
		const csp = appliquerEntetes(res, true, ISSUER).headers.get('content-security-policy');
		expect(csp).toContain("form-action 'self' https://sso.test;");
		expect(csp).toContain("script-src 'self' 'nonce-abc'");
	});

	it('laisse la CSP intacte sans émetteur valide', () => {
		expect(cspAvecKeycloak(CSP, origineDe(''))).toBe(CSP);
		expect(origineDe('https://sso.test/realms/r')).toBe('https://sso.test');
	});

	it('gère form-action en dernière directive', () => {
		expect(cspAvecKeycloak("base-uri 'self'; form-action 'self'", 'https://k.test')).toBe(
			"base-uri 'self'; form-action 'self' https://k.test"
		);
	});
});
