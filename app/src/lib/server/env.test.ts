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
});
