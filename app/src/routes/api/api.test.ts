import { beforeEach, describe, expect, it, vi } from 'vitest';

const detailSujet = vi.fn();
const rechercher = vi.fn();
vi.mock('#lib/server/db', () => ({ getSql: () => ({}) }));
vi.mock('#lib/server/donnees/detail', () => ({ detailSujet }));
vi.mock('#lib/server/donnees/recherche', () => ({ rechercher }));

const sujets = await import('./sujets/[id]/+server');
const recherche = await import('./recherche/+server');
const locals = { user: { id: 7, oidcSub: 's', nom: 'N' } };

const appelSujet = (id: string) =>
	sujets.GET({ locals, params: { id } } as unknown as Parameters<typeof sujets.GET>[0]);
const appelRecherche = (query: string) =>
	recherche.GET({
		locals,
		url: new URL(`http://x/api/recherche?${query}`)
	} as unknown as Parameters<typeof recherche.GET>[0]);

describe('GET /api/sujets/[id]', () => {
	beforeEach(() => detailSujet.mockReset());

	it('200 sans cache', async () => {
		detailSujet.mockResolvedValue({ id: 3 });
		const res = await appelSujet('3');
		expect(res.status).toBe(200);
		expect(res.headers.get('cache-control')).toBe('no-store');
		expect(detailSujet).toHaveBeenCalledWith({}, 7, 3);
	});

	it.each(['abc', '0', '-1', '1.5', '1 or 1=1'])('400 pour %s', async (id) => {
		expect((await appelSujet(id)).status).toBe(400);
		expect(detailSujet).not.toHaveBeenCalled();
	});

	it("404 si le sujet n'existe pas", async () => {
		detailSujet.mockResolvedValue(null);
		expect((await appelSujet('9')).status).toBe(404);
	});
});

describe('GET /api/recherche', () => {
	beforeEach(() => rechercher.mockReset());

	it('transmet filtres et requête bornée, sans cache', async () => {
		rechercher.mockResolvedValue([]);
		const res = await appelRecherche(`q=${'a'.repeat(500)}&d=cyber&u=1`);
		expect(res.headers.get('cache-control')).toBe('no-store');
		const [, userId, filtres, q] = rechercher.mock.calls[0];
		expect(userId).toBe(7);
		expect(filtres).toMatchObject({ domaines: ['cyber'], urgent: true });
		expect(q).toHaveLength(200);
	});
});
