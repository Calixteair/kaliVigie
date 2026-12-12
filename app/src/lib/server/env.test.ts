import { describe, expect, it, vi } from 'vitest';

vi.mock('$app/env/private', () => ({}));

const { parseEnv } = await import('./env');

describe('parseEnv', () => {
	it('exige DATABASE_URL', () => {
		expect(() => parseEnv({})).toThrow('DATABASE_URL');
		expect(() => parseEnv({ DATABASE_URL: '  ' })).toThrow('DATABASE_URL');
	});

	it("refuse une URL qui n'est pas Postgres", () => {
		expect(() => parseEnv({ DATABASE_URL: 'mysql://h/db' })).toThrow('postgres://');
	});

	it('ne divulgue pas la valeur invalide', () => {
		expect(() => parseEnv({ DATABASE_URL: 'secret-value' })).not.toThrow(/secret-value/);
	});

	it('accepte postgres:// et postgresql://', () => {
		expect(parseEnv({ DATABASE_URL: 'postgres://u:p@h/db' }).databaseUrl).toBe(
			'postgres://u:p@h/db'
		);
		expect(parseEnv({ DATABASE_URL: 'postgresql://h/db' }).databaseUrl).toBe('postgresql://h/db');
	});

	it('laisse Keycloak optionnel et normalise issuer', () => {
		const base = parseEnv({ DATABASE_URL: 'postgres://h/db' });
		expect(base.keycloak).toEqual({
			issuer: '',
			clientId: '',
			clientSecret: '',
			sessionSecret: ''
		});
		const full = parseEnv({
			DATABASE_URL: 'postgres://h/db',
			KEYCLOAK_ISSUER: 'https://sso.test/realm/'
		});
		expect(full.keycloak.issuer).toBe('https://sso.test/realm');
	});

	describe('secrets optionnels', () => {
		const base = { DATABASE_URL: 'postgres://h/db' };

		it('accepte un SESSION_SECRET de 32 caractères', () => {
			const secret = 'a'.repeat(32);
			expect(parseEnv({ ...base, SESSION_SECRET: secret }).keycloak.sessionSecret).toBe(secret);
		});

		it('traite un SESSION_SECRET vide comme absent (src/env.ts rend absent en chaîne vide)', () => {
			expect(() => parseEnv({ ...base, SESSION_SECRET: '' })).not.toThrow();
			expect(() => parseEnv({ ...base, KEYCLOAK_CLIENT_SECRET: '' })).not.toThrow();
		});

		it('refuse un SESSION_SECRET blanc ou trop court, sans divulguer la valeur', () => {
			expect(() => parseEnv({ ...base, SESSION_SECRET: '   ' })).toThrow('SESSION_SECRET');
			expect(() => parseEnv({ ...base, SESSION_SECRET: 'court-secret' })).toThrow('32');
			expect(() => parseEnv({ ...base, SESSION_SECRET: 'court-secret' })).not.toThrow(
				/court-secret/
			);
		});

		it('refuse un KEYCLOAK_CLIENT_SECRET vide mais accepte son absence', () => {
			expect(() => parseEnv({ ...base, KEYCLOAK_CLIENT_SECRET: ' ' })).toThrow(
				'KEYCLOAK_CLIENT_SECRET'
			);
			expect(() => parseEnv(base)).not.toThrow();
		});
	});
	describe('production et contournement de dev', () => {
		const base = { DATABASE_URL: 'postgres://h/db' };
		const prod = {
			...base,
			KEYCLOAK_ISSUER: 'https://sso.test/realms/r',
			KEYCLOAK_CLIENT_ID: 'kalivigie',
			KEYCLOAK_CLIENT_SECRET: 'secret',
			SESSION_SECRET: 'a'.repeat(32)
		};

		it('exige Keycloak et SESSION_SECRET en production', () => {
			expect(parseEnv(prod, 'production').production).toBe(true);
			for (const name of Object.keys(prod).filter((k) => k !== 'DATABASE_URL')) {
				expect(() => parseEnv({ ...prod, [name]: '' }, 'production')).toThrow(name);
			}
		});

		it('refuse DEV_AUTH_BYPASS=1 avec NODE_ENV=production', () => {
			expect(() => parseEnv({ ...prod, DEV_AUTH_BYPASS: '1' }, 'production')).toThrow(
				'DEV_AUTH_BYPASS'
			);
			expect(() => parseEnv({ ...base, DEV_AUTH_BYPASS: '1' }, 'production')).toThrow(
				'DEV_AUTH_BYPASS'
			);
		});

		it('accepte DEV_AUTH_BYPASS=1 hors production, sans Keycloak', () => {
			expect(parseEnv({ ...base, DEV_AUTH_BYPASS: '1' }, 'development').devAuthBypass).toBe(true);
			expect(parseEnv({ ...base, DEV_AUTH_BYPASS: '0' }, 'development').devAuthBypass).toBe(false);
			expect(parseEnv(base, 'development').devAuthBypass).toBe(false);
		});

		it('refuse DEV_AUTH_BYPASS si ORIGIN est un hôte public', () => {
			const dev = { ...base, DEV_AUTH_BYPASS: '1' };
			for (const ORIGIN of [
				'https://vigie.calixteair.fr',
				'http://localhost.evil.com',
				'pas une url'
			]) {
				expect(() => parseEnv({ ...dev, ORIGIN }, 'development')).toThrow('ORIGIN');
			}
			for (const ORIGIN of ['http://localhost:3010', 'http://127.0.0.1:3000', '']) {
				expect(parseEnv({ ...dev, ORIGIN }, 'development').devAuthBypass).toBe(true);
			}
		});

		it('exige un KEYCLOAK_ISSUER en https:// en production', () => {
			for (const KEYCLOAK_ISSUER of ['http://sso.test/realms/r', 'sso.test/realms/r']) {
				expect(() => parseEnv({ ...prod, KEYCLOAK_ISSUER }, 'production')).toThrow('https://');
			}
			expect(() => parseEnv({ ...prod, KEYCLOAK_ISSUER: 'http://sso.test/r' })).not.toThrow();
		});

		it('refuse une valeur de DEV_AUTH_BYPASS inattendue', () => {
			expect(() => parseEnv({ ...base, DEV_AUTH_BYPASS: 'oui' }, 'development')).toThrow(
				'DEV_AUTH_BYPASS'
			);
		});
	});

	describe('seuils', () => {
		const base = { DATABASE_URL: 'postgres://h/db' };

		it('vaut 0,4 et 0,7 par défaut', () => {
			const cfg = parseEnv({ ...base, SEUIL_IMPORTANT: '' }, 'test');
			expect([cfg.seuilImportant, cfg.seuilMajeur]).toEqual([0.4, 0.7]);
		});

		it('lit des seuils valides', () => {
			const cfg = parseEnv({ ...base, SEUIL_IMPORTANT: '0.3', SEUIL_MAJEUR: '0.9' }, 'test');
			expect([cfg.seuilImportant, cfg.seuilMajeur]).toEqual([0.3, 0.9]);
		});

		it('refuse un seuil hors de 0..1, illisible, ou inversé', () => {
			expect(() => parseEnv({ ...base, SEUIL_MAJEUR: '1.5' }, 'test')).toThrow('SEUIL_MAJEUR');
			expect(() => parseEnv({ ...base, SEUIL_IMPORTANT: 'x' }, 'test')).toThrow('SEUIL_IMPORTANT');
			expect(() =>
				parseEnv({ ...base, SEUIL_IMPORTANT: '0.8', SEUIL_MAJEUR: '0.5' }, 'test')
			).toThrow('SEUIL_IMPORTANT');
		});
	});
});
