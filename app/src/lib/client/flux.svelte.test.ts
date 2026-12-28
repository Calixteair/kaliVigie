// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SujetDetail, SujetLigne } from '#lib/types';

vi.mock('$app/navigation', () => ({ replaceState: vi.fn() }));
vi.mock('./trier', () => ({
	trierSujet: vi.fn(() => Promise.resolve({ ok: true })),
	annulerSujet: vi.fn()
}));

import { ATTENTE_NAVIGATION_MS, ControleurFlux, FRAICHEUR_CACHE_MS } from './flux.svelte';

const sujets = Array.from({ length: 20 }, (_, i) => ({ id: i + 1 }) as SujetLigne);
const detail = (id: number) => ({ id }) as SujetDetail;
const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>((url) =>
	Promise.resolve(new Response(JSON.stringify(detail(Number(url.split('/').pop())))))
);

const controleur = () => {
	const ctrl = new ControleurFlux(
		() => ({ sujets, detail: null }),
		() => true
	);
	ctrl.sel = 1;
	return ctrl;
};
const appels = () => fetchMock.mock.calls.map(([url]) => url);

beforeEach(() => {
	vi.useFakeTimers();
	fetchMock.mockClear();
	vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
	vi.useRealTimers();
	vi.unstubAllGlobals();
});

describe('ControleurFlux, chargement du détail', () => {
	it('une touche maintenue sur 19 sujets ne demande que le dernier', async () => {
		const ctrl = controleur();
		for (let i = 0; i < 19; i++) {
			ctrl.deplacer(1);
			await vi.advanceTimersByTimeAsync(30); // répétition clavier
		}
		expect(fetchMock).not.toHaveBeenCalled();
		await vi.advanceTimersByTimeAsync(ATTENTE_NAVIGATION_MS);
		expect(appels()).toEqual(['/api/sujets/20']);
		expect(ctrl.detail?.id).toBe(20);
	});

	it('un clic charge tout de suite, puis le cache récent évite un second appel', async () => {
		const ctrl = controleur();
		ctrl.choisir(5, true);
		await vi.advanceTimersByTimeAsync(0);
		expect(appels()).toEqual(['/api/sujets/5']);
		ctrl.choisir(6, true);
		ctrl.choisir(5, true);
		await vi.advanceTimersByTimeAsync(0);
		expect(appels()).toEqual(['/api/sujets/5', '/api/sujets/6']);
		expect(ctrl.detail?.id).toBe(5);
	});

	it('redemande le serveur une fois le cache périmé', async () => {
		const ctrl = controleur();
		ctrl.choisir(3, true);
		await vi.advanceTimersByTimeAsync(FRAICHEUR_CACHE_MS + 1);
		ctrl.choisir(3, true);
		await vi.advanceTimersByTimeAsync(0);
		expect(appels()).toEqual(['/api/sujets/3', '/api/sujets/3']);
	});

	it("une demande remplacée est annulée sans afficher d'erreur", async () => {
		const ctrl = controleur();
		ctrl.choisir(7, true);
		const signal = (fetchMock.mock.calls[0][1] as RequestInit).signal;
		ctrl.choisir(8, true);
		expect(signal?.aborted).toBe(true);
		await vi.advanceTimersByTimeAsync(0);
		expect(ctrl.erreurDetail).toBe(false);
		expect(ctrl.detail?.id).toBe(8);
	});

	it('une série de « lu » rapides ne demande que le sujet final', async () => {
		const ctrl = controleur();
		for (let id = 1; id <= 15; id++) {
			await ctrl.decider(id, 'lu', false);
			ctrl.synchroniser(); // le tri recharge les données de la page
			await vi.advanceTimersByTimeAsync(100);
		}
		expect(fetchMock).not.toHaveBeenCalled();
		await vi.advanceTimersByTimeAsync(ATTENTE_NAVIGATION_MS);
		expect(appels()).toEqual(['/api/sujets/16']);
	});
});
