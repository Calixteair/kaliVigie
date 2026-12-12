import { describe, expect, it, vi } from 'vitest';
import { executer } from './actions';

// `redirect` de SvelteKit résout sa branche navigateur sous vitest : on ne garde que son contrat
vi.mock('@sveltejs/kit', async (original) => ({
	...(await original<typeof import('@sveltejs/kit')>()),
	redirect: (status: number, location: string) => {
		throw { status, location };
	}
}));

const ctx = (action: string, referer: string, enhance = false) => ({
	request: new Request(`http://x.test/${action}`, {
		method: 'POST',
		headers: { referer, ...(enhance ? { 'x-sveltekit-action': 'true' } : {}) }
	}),
	url: new URL(`http://x.test/${action}`)
});

/** Cible de la redirection 303 levée par `executer`, ou le résultat renvoyé. */
async function issue(
	action: string,
	referer: string,
	resultat: Record<string, unknown>,
	enhance = false
) {
	try {
		return await executer(ctx(action, referer, enhance), async () => ({ ok: true, ...resultat }));
	} catch (e) {
		const r = e as { status?: number; location?: string };
		return { status: r.status, location: r.location };
	}
}

describe('redirection après action sans JS', () => {
	it('un tri ajoute annulable, filtres et ?s= conservés', async () => {
		const r = await issue('?/trier', 'http://x.test/?d=cyber&s=4', { sujet: 12, action: 'lu' });
		expect(r).toEqual({ status: 303, location: '/?d=cyber&s=4&annulable=12' });
	});

	it('remplace un annulable précédent et retire les clés /…', async () => {
		const r = await issue('?/trier', 'http://x.test/?/annuler&annulable=3&d=ia', { sujet: 9 });
		expect(r).toMatchObject({ location: '/?d=ia&annulable=9' });
	});

	it.each(['?/annuler', '?/vueEnregistrer', '?/domaine'])('%s retire annulable', async (action) => {
		const r = await issue(action, 'http://x.test/?annulable=5&d=ia', { sujet: 5 });
		expect(r).toMatchObject({ status: 303, location: '/?d=ia' });
	});

	it('ignore un Referer d’un autre site', async () => {
		const r = await issue('?/trier', 'https://evil.test/x', { sujet: 2 });
		expect(r).toMatchObject({ location: '/?annulable=2' });
	});

	it('avec use:enhance, renvoie le résultat sans redirection', async () => {
		const r = await issue('?/trier', 'http://x.test/', { sujet: 2 }, true);
		expect(r).toMatchObject({ ok: true, sujet: 2 });
	});
});
