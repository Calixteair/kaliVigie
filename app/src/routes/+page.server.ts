import { filtresDepuisUrl } from '#lib/filtres';
import { requireUser } from '#lib/server/auth/guard';
import { getSql } from '#lib/server/db';
import { entierPositif } from '#lib/server/donnees/commun';
import { executer } from '#lib/server/donnees/actions';
import { detailSujet } from '#lib/server/donnees/detail';
import { identifiant, jsonFiltres, numeroPage, parmi, texte } from '#lib/server/donnees/entrees';
import { flux } from '#lib/server/donnees/flux';
import { annuler, trier } from '#lib/server/donnees/tri';
import { enregistrerVue, renommerVue, supprimerVue } from '#lib/server/donnees/vues';
import { estPrechargement, marquerVisite } from '#lib/server/donnees/visite';
import type { ActionTri } from '#lib/types';
import { error } from '@sveltejs/kit';
import type { Actions, PageServerLoad } from './$types';

const ACTIONS_TRI: readonly ActionTri[] = ['lu', 'plus_tard', 'pas_interesse'];

export const load: PageServerLoad = async ({ locals, url, request }) => {
	const user = requireUser(locals);
	const sql = getSql();
	const filtres = filtresDepuisUrl(url.searchParams);
	const ouvert = url.searchParams.get('s');
	const idOuvert = ouvert === null ? null : entierPositif(ouvert);
	if (ouvert !== null && idOuvert === null) error(400, 'Sujet invalide');
	if (!estPrechargement(request.headers)) await marquerVisite(sql, user.id);
	const [lot, detail] = await Promise.all([
		flux(sql, user.id, filtres, numeroPage(url.searchParams.get('page'))),
		idOuvert ? detailSujet(sql, user.id, idOuvert) : null
	]);
	return { flux: lot, detail, filtres };
};

export const actions: Actions = {
	trier: ({ locals, request, url }) =>
		executer({ request, url }, async () => {
			const user = requireUser(locals);
			const f = await request.formData();
			const sujet = identifiant(f.get('sujet'), 'sujet');
			const action = parmi(f.get('action'), ACTIONS_TRI, 'action');
			return (await trier(getSql(), user.id, sujet, action)) ? { ok: true, sujet, action } : null;
		}),
	annuler: ({ locals, request, url }) =>
		executer({ request, url }, async () => {
			const user = requireUser(locals);
			const sujet = identifiant((await request.formData()).get('sujet'), 'sujet');
			await annuler(getSql(), user.id, sujet);
			return { ok: true, sujet };
		}),
	vueEnregistrer: ({ locals, request, url }) =>
		executer({ request, url }, async () => {
			const user = requireUser(locals);
			const f = await request.formData();
			const id = await enregistrerVue(
				getSql(),
				user.id,
				texte(f.get('nom'), 'nom', 200),
				jsonFiltres(f.get('filtres'))
			);
			return { ok: true, id };
		}),
	vueRenommer: ({ locals, request, url }) =>
		executer({ request, url }, async () => {
			const user = requireUser(locals);
			const f = await request.formData();
			const id = identifiant(f.get('id'), 'id');
			const fait = await renommerVue(getSql(), user.id, id, texte(f.get('nom'), 'nom', 200));
			return fait ? { ok: true, id } : null;
		}),
	vueSupprimer: ({ locals, request, url }) =>
		executer({ request, url }, async () => {
			const user = requireUser(locals);
			const id = identifiant((await request.formData()).get('id'), 'id');
			return (await supprimerVue(getSql(), user.id, id)) ? { ok: true, id } : null;
		})
};
