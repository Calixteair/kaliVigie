// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest';

const goto = vi.fn();
const invalidateAll = vi.fn();
// `deserialize` réel exige l'init du transport SvelteKit : on lit le JSON tel quel.
vi.mock('$app/forms', () => ({ deserialize: (texte: string) => JSON.parse(texte) }));
vi.mock('$app/navigation', () => ({
	goto: (...a: unknown[]) => goto(...a),
	invalidateAll: () => invalidateAll()
}));

import { interpreter } from './trier';

const reponse = (corps: unknown, init: ResponseInit = { status: 200 }) =>
	new Response(JSON.stringify(corps), init);
const succes = () => reponse({ type: 'success', status: 200, data: { ok: true } });

beforeEach(() => {
	goto.mockReset();
	invalidateAll.mockReset();
});

describe('interpreter', () => {
	it('accepte un succès et recharge les données', async () => {
		expect(await interpreter(succes())).toEqual({ ok: true });
		expect(invalidateAll).toHaveBeenCalledOnce();
	});

	it('refuse une redirection et la suit (session expirée)', async () => {
		const r = reponse({ type: 'redirect', status: 303, location: '/auth/login' });
		const res = await interpreter(r);
		expect(res.ok).toBe(false);
		expect(goto).toHaveBeenCalledWith('/auth/login', { invalidateAll: true });
		expect(invalidateAll).not.toHaveBeenCalled();
	});

	it('ne suit pas une redirection vers un autre site', async () => {
		await interpreter(reponse({ type: 'redirect', status: 303, location: '//exemple.org' }));
		await interpreter(reponse({ type: 'redirect', status: 303, location: 'https://exemple.org' }));
		expect(goto).not.toHaveBeenCalled();
	});

	it('signale un échec ou une erreur sans rien annoncer', async () => {
		const echec = reponse({ type: 'failure', status: 400, data: { message: 'non' } });
		const erreur = reponse({ type: 'error', status: 500, error: { message: 'x' } });
		expect((await interpreter(echec)).ok).toBe(false);
		expect((await interpreter(erreur)).ok).toBe(false);
		expect(invalidateAll).not.toHaveBeenCalled();
	});

	it('explique un refus 403', async () => {
		const res = await interpreter(
			reponse({ type: 'error', status: 403, error: {} }, { status: 403 })
		);
		expect(res).toEqual({ ok: false, message: expect.stringContaining('pas le droit') });
	});
});
