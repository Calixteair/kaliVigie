import { fail } from '@sveltejs/kit';
import { requireAdmin, requireUser } from '#lib/server/auth/guard';
import { getSql } from '#lib/server/db';
import { executer } from '#lib/server/donnees/actions';
import { booleen, identifiant, parmi, texte } from '#lib/server/donnees/entrees';
import {
	ajouterProduit,
	inventaire,
	majDomaine,
	CHAMPS_NOTIFICATIONS,
	majNotifications,
	NIVEAUX,
	preferencesNotifications,
	retirerProduit
} from '#lib/server/donnees/reglages';
import { domainesAvecCompte } from '#lib/server/donnees/flux';
import type { Actions, PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ locals }) => {
	const user = requireUser(locals);
	const sql = getSql();
	const [domaines, produits, notifications] = await Promise.all([
		domainesAvecCompte(sql, user.id),
		inventaire(sql),
		preferencesNotifications(sql, user.id)
	]);
	return { domaines, inventaire: produits, notifications };
};

export const actions: Actions = {
	domaine: ({ locals, request, url }) =>
		executer({ request, url }, async () => {
			const user = requireUser(locals);
			const f = await request.formData();
			const pack = texte(f.get('pack'), 'pack', 40);
			const niveau = parmi(f.get('niveau'), NIVEAUX, 'niveau');
			return (await majDomaine(getSql(), user.id, pack, booleen(f.get('actif')), niveau))
				? { ok: true }
				: null;
		}),
	notifications: async ({ locals, request, url }) => {
		const resultat = await executer({ request, url }, async () => {
			const user = requireUser(locals);
			const f = await request.formData();
			const champ = parmi(f.get('champ'), CHAMPS_NOTIFICATIONS, 'champ');
			const valeur = parmi(f.get('valeur'), ['true', 'false'], 'valeur') === 'true';
			return (await majNotifications(getSql(), user.id, champ, valeur)) ? { ok: true } : null;
		});
		// Sans JS, `form` ne dit pas quelle action a échoué : on l'ajoute pour afficher l'erreur dans la bonne section.
		if ('ok' in resultat) return resultat;
		return fail(resultat.status, { ...resultat.data, action: 'notifications' as const });
	},
	inventaireAjouter: ({ locals, request, url }) =>
		executer({ request, url }, async () => {
			requireAdmin(locals);
			const f = await request.formData();
			const alias = texte(f.get('alias') ?? '', 'alias', 2000).split(',');
			await ajouterProduit(getSql(), texte(f.get('produit'), 'produit', 200), alias);
			return { ok: true };
		}),
	inventaireRetirer: ({ locals, request, url }) =>
		executer({ request, url }, async () => {
			requireAdmin(locals);
			const id = identifiant((await request.formData()).get('id'), 'id');
			return (await retirerProduit(getSql(), id)) ? { ok: true } : null;
		})
};
