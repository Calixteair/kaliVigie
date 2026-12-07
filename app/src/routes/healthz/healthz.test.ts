import { beforeEach, describe, expect, it, vi } from 'vitest';

const isDbUp = vi.fn<() => Promise<boolean>>();
vi.mock('#lib/server/db', () => ({ isDbUp }));

const { GET } = await import('./+server');
const call = () => GET({} as Parameters<typeof GET>[0]);

describe('GET /healthz', () => {
	beforeEach(() => isDbUp.mockReset());

	it('200 quand la base répond', async () => {
		isDbUp.mockResolvedValue(true);
		const res = await call();
		expect(res.status).toBe(200);
		expect(res.headers.get('cache-control')).toBe('no-store');
		expect(await res.json()).toEqual({ status: 'ok', db: true });
	});

	it('503 sans détail quand la base est indisponible', async () => {
		isDbUp.mockResolvedValue(false);
		const res = await call();
		expect(res.status).toBe(503);
		expect(res.headers.get('cache-control')).toBe('no-store');
		expect(await res.json()).toEqual({ status: 'error', db: false });
	});
});
