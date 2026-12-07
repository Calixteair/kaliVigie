import { afterEach, describe, expect, it, vi } from 'vitest';

const query = vi.fn();
const getConfig = vi.fn(() => ({ databaseUrl: 'postgres://h/db' }));
vi.mock('postgres', () => ({ default: () => Object.assign(query, { end: vi.fn() }) }));
vi.mock('./env', () => ({ getConfig: () => getConfig() }));

const { isDbUp } = await import('./db');

afterEach(() => {
	vi.useRealTimers();
	vi.restoreAllMocks();
});

describe('isDbUp', () => {
	it('vrai quand select 1 passe', async () => {
		query.mockResolvedValueOnce([{ '?column?': 1 }]);
		expect(await isDbUp()).toBe(true);
	});

	it('faux, sans lever, quand la requête échoue', async () => {
		const log = vi.spyOn(console, 'error').mockImplementation(() => {});
		query.mockRejectedValueOnce(new Error('postgres://u:pw@h/db refusé'));
		expect(await isDbUp()).toBe(false);
		expect(log).toHaveBeenCalledWith(expect.stringContaining('base injoignable'));
		expect(String(log.mock.calls[0])).not.toContain('pw');
	});

	it('faux quand le délai de 2 s est dépassé', async () => {
		vi.useFakeTimers();
		const log = vi.spyOn(console, 'error').mockImplementation(() => {});
		query.mockReturnValueOnce(new Promise(() => {}));
		const result = isDbUp();
		await vi.advanceTimersByTimeAsync(2000);
		expect(await result).toBe(false);
		expect(log).toHaveBeenCalledWith(expect.stringContaining('délai dépassé'));
	});

	it('faux avec un log distinct quand la configuration est invalide', async () => {
		const log = vi.spyOn(console, 'error').mockImplementation(() => {});
		getConfig.mockImplementationOnce(() => {
			throw new Error('DATABASE_URL invalide');
		});
		vi.resetModules();
		const { isDbUp: fresh } = await import('./db');
		expect(await fresh()).toBe(false);
		expect(log).toHaveBeenCalledWith(expect.stringContaining('configuration invalide'));
		expect(log).not.toHaveBeenCalledWith(expect.stringContaining('base injoignable'));
	});
});
