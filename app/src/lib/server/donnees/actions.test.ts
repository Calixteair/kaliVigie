import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { creerBase, DATABASE_URL, grainer, graineBase, type BaseJetable } from './bd.testutil';
import { ErreurValidation } from './commun';
import { compter, domainesAvecCompte, flux } from './flux';
import {
	ajouterProduit,
	inventaire,
	majDomaine,
	majNotifications,
	preferencesNotifications,
	retirerProduit
} from './reglages';
import { annuler, trier } from './tri';
import { enregistrerVue, listerVues, renommerVue, supprimerVue } from './vues';
import { marquerVisite } from './visite';

describe.skipIf(!DATABASE_URL)('actions (Postgres)', () => {
	let base: BaseJetable;
	let user = 0;
	let autre = 0;
	let sujet = 0;

	beforeAll(async () => {
		base = await creerBase();
		({ user, autre } = await graineBase(base.sql));
		sujet = (await grainer(base.sql, { titre: 'Sujet', importance: 0.9 })).sujet;
	});
	afterAll(async () => base?.fermer());

	const statut = async (u = user) =>
		(await flux(base.sql, u, { statut: ['a_trier', 'lu', 'plus_tard', 'pas_interesse'] }, 1))
			.sujets[0]?.statut;
	const votes = async () =>
		base.sql`select valeur from votes where user_id = ${user} and sujet_id = ${sujet}`;

	describe('tri', () => {
		it('lu, plus tard : une seule décision, la dernière', async () => {
			expect(await trier(base.sql, user, sujet, 'lu')).toBe(true);
			expect(await statut()).toBe('lu');
			await trier(base.sql, user, sujet, 'plus_tard');
			expect(await statut()).toBe('plus_tard');
			expect(await base.sql`select 1 from feedback where user_id = ${user}`).toHaveLength(1);
		});

		it('pas intéressé = archive + vote -1, annuler retire les deux', async () => {
			await trier(base.sql, user, sujet, 'pas_interesse');
			expect(await statut()).toBe('pas_interesse');
			expect(await votes()).toEqual([{ valeur: -1 }]);
			expect(await annuler(base.sql, user, sujet)).toBe(true);
			expect(await statut()).toBe('a_trier');
			expect(await votes()).toHaveLength(0);
			expect(await annuler(base.sql, user, sujet)).toBe(false);
		});

		it("changer d'avis après pas intéressé retire le vote -1 mais pas un vote positif", async () => {
			await trier(base.sql, user, sujet, 'pas_interesse');
			await trier(base.sql, user, sujet, 'lu');
			expect(await votes()).toHaveLength(0);
			await base.sql`insert into votes (user_id, sujet_id, valeur) values (${user}, ${sujet}, 1)`;
			await trier(base.sql, user, sujet, 'plus_tard');
			expect(await votes()).toEqual([{ valeur: 1 }]);
			await annuler(base.sql, user, sujet);
		});

		it("sujet inconnu : faux, rien d'écrit ; l'autre utilisateur n'est pas touché", async () => {
			expect(await trier(base.sql, user, 987654, 'lu')).toBe(false);
			await trier(base.sql, autre, sujet, 'lu');
			await annuler(base.sql, user, sujet);
			expect(await statut(autre)).toBe('lu');
			await annuler(base.sql, autre, sujet);
		});
	});

	describe('vues', () => {
		it('enregistrer, lister avec compte, filtres validés avant stockage', async () => {
			const id = await enregistrerVue(base.sql, user, ' Matin ', {
				domaines: ['cyber'],
				urgent: true,
				piege: 'x',
				tri: 'zz'
			});
			const [{ filtres }] = await base.sql<
				{ filtres: unknown }[]
			>`select filtres from vues where id = ${id}`;
			expect(filtres).toEqual({ domaines: ['cyber'], urgent: true });
			const vues = await listerVues(base.sql, user, async (fs) => fs.map(() => 7));
			expect(vues).toEqual([
				{ id, nom: 'Matin', filtres: { domaines: ['cyber'], urgent: true }, compte: 7 }
			]);
		});

		it('le flux fournit le vrai compte de la vue', async () => {
			const r = await flux(base.sql, user, {}, 1);
			expect(r.vues[0]).toMatchObject({ nom: 'Matin', compte: 0 });
		});

		it('compte plusieurs jeux de filtres en une seule requête', async () => {
			expect(await compter(base.sql, user, [])).toEqual([]);
			const jeux = [{}, { domaines: ['ia'] }, { urgent: true }, { domaines: ['cyber'] }];
			const comptes = await compter(base.sql, user, jeux);
			const totaux = await Promise.all(
				jeux.map(async (f) => (await flux(base.sql, user, f, 1)).total)
			);
			expect(comptes).toEqual(totaux);
		});

		it('même nom : les filtres sont remplacés ; nom invalide refusé', async () => {
			const id = await enregistrerVue(base.sql, user, 'Matin', { domaines: ['ia'] });
			expect((await listerVues(base.sql, user, async (fs) => fs.map(() => 0)))[0].filtres).toEqual({
				domaines: ['ia']
			});
			expect(await base.sql`select 1 from vues`).toHaveLength(1);
			expect(id).toBeGreaterThan(0);
			await expect(enregistrerVue(base.sql, user, '   ', {})).rejects.toBeInstanceOf(
				ErreurValidation
			);
			await expect(enregistrerVue(base.sql, user, 'x'.repeat(61), {})).rejects.toBeInstanceOf(
				ErreurValidation
			);
		});

		it("limitées à l'utilisateur : renommer et supprimer refusés pour un autre", async () => {
			const [{ id }] = await base.sql<
				{ id: number }[]
			>`select id::int from vues where user_id = ${user}`;
			expect(await renommerVue(base.sql, autre, id, 'Volé')).toBe(false);
			expect(await supprimerVue(base.sql, autre, id)).toBe(false);
			expect(await listerVues(base.sql, autre, async (fs) => fs.map(() => 0))).toEqual([]);
			expect(await renommerVue(base.sql, user, id, 'Soir')).toBe(true);
		});

		it('renommer vers un nom pris : erreur de validation ; plafond de vues', async () => {
			await enregistrerVue(base.sql, user, 'Autre', {});
			const [{ id }] = await base.sql<
				{ id: number }[]
			>`select id::int from vues where nom = 'Autre'`;
			await expect(renommerVue(base.sql, user, id, 'Soir')).rejects.toBeInstanceOf(
				ErreurValidation
			);
			for (let i = 0; i < 18; i++) await enregistrerVue(base.sql, user, `v${i}`, {});
			await expect(enregistrerVue(base.sql, user, 'de trop', {})).rejects.toBeInstanceOf(
				ErreurValidation
			);
			expect(await supprimerVue(base.sql, user, id)).toBe(true);
		});
	});

	describe('réglages', () => {
		it('domaine : upsert dans user_packs', async () => {
			expect(await majDomaine(base.sql, user, 'ia', false, 'majeur')).toBe(true);
			expect(await majDomaine(base.sql, user, 'ia', true, 'tout')).toBe(true);
			const ia = (await domainesAvecCompte(base.sql, user)).find((d) => d.id === 'ia');
			expect(ia).toMatchObject({ actif: true, niveau: 'tout' });
			expect(await base.sql`select 1 from user_packs where user_id = ${user}`).toHaveLength(1);
			expect(await majDomaine(base.sql, user, 'inconnu', true, 'tout')).toBe(false);
		});

		it('notifications : actives par défaut, un champ à la fois, seulement cet utilisateur', async () => {
			expect(await preferencesNotifications(base.sql, user)).toEqual({
				email: null,
				ntfy: false,
				digestMail: true,
				alertesUrgentes: true
			});
			expect(await majNotifications(base.sql, user, 'digest_mail', false)).toBe(true);
			expect(await preferencesNotifications(base.sql, user)).toMatchObject({
				digestMail: false,
				alertesUrgentes: true
			});
			expect(await majNotifications(base.sql, user, 'alertes_urgentes', false)).toBe(true);
			expect(await preferencesNotifications(base.sql, user)).toMatchObject({
				digestMail: false,
				alertesUrgentes: false
			});
			await majNotifications(base.sql, user, 'digest_mail', true);
			expect(await preferencesNotifications(base.sql, user)).toMatchObject({
				digestMail: true,
				alertesUrgentes: false
			});
			expect(await preferencesNotifications(base.sql, autre)).toMatchObject({
				digestMail: true,
				alertesUrgentes: true
			});
		});

		it('notifications : ntfy est un booléen, le topic ne sort pas', async () => {
			await base.sql`update users set ntfy_topic = 'secret-topic' where id = ${autre}`;
			const prefs = await preferencesNotifications(base.sql, autre);
			expect(prefs?.ntfy).toBe(true);
			expect(JSON.stringify(prefs)).not.toContain('secret-topic');
			await base.sql`update users set ntfy_topic = null where id = ${autre}`;
			expect((await preferencesNotifications(base.sql, autre))?.ntfy).toBe(false);
		});

		it('notifications : utilisateur inconnu, rien écrit ; email vide = aucune adresse', async () => {
			expect(await majNotifications(base.sql, 987654, 'digest_mail', false)).toBe(false);
			expect(await preferencesNotifications(base.sql, 987654)).toBeNull();
			await base.sql`update users set email = '  ' where id = ${autre}`;
			expect((await preferencesNotifications(base.sql, autre))?.email).toBeNull();
			await base.sql`update users set email = 'deux@exemple.fr' where id = ${autre}`;
			expect((await preferencesNotifications(base.sql, autre))?.email).toBe('deux@exemple.fr');
		});

		it('inventaire global : ajout, alias remplacés, retrait', async () => {
			await ajouterProduit(base.sql, ' Fortinet ', ['FortiOS', 'fortios', ' ']);
			await ajouterProduit(base.sql, 'FORTINET', ['forti']);
			const liste = await inventaire(base.sql);
			expect(liste).toEqual([{ id: expect.any(Number), produit: 'Fortinet', alias: ['forti'] }]);
			expect((await base.sql`select user_id from inventaire`)[0].user_id).toBeNull();
			expect(await retirerProduit(base.sql, liste[0].id)).toBe(true);
			expect(await retirerProduit(base.sql, liste[0].id)).toBe(false);
		});

		it('inventaire : mêmes validations que le CLI du worker', async () => {
			await expect(ajouterProduit(base.sql, 'Go', [])).rejects.toBeInstanceOf(ErreurValidation);
			await expect(ajouterProduit(base.sql, '  ', [])).rejects.toBeInstanceOf(ErreurValidation);
			await expect(ajouterProduit(base.sql, 'x'.repeat(101), [])).rejects.toBeInstanceOf(
				ErreurValidation
			);
			await expect(ajouterProduit(base.sql, 'Golang', ['go'])).rejects.toBeInstanceOf(
				ErreurValidation
			);
			expect(await inventaire(base.sql)).toEqual([]);
		});

		it('le retrait ne touche pas un inventaire par utilisateur', async () => {
			const [{ id }] = await base.sql<{ id: number }[]>`
				insert into inventaire (user_id, produit) values (${user}, 'Privé') returning id::int`;
			expect(await retirerProduit(base.sql, id)).toBe(false);
		});
	});

	describe('visite', () => {
		const lire = async () =>
			(
				await base.sql<{ d: Date | null; p: Date | null }[]>`
			select derniere_visite_le as d, visite_precedente_le as p from users where id = ${user}`
			)[0];

		it('première visite, visite rapprochée, puis nouvelle visite après 30 minutes', async () => {
			await marquerVisite(base.sql, user);
			const premiere = await lire();
			expect(premiere.d).not.toBeNull();
			expect(premiere.p).toBeNull();
			await marquerVisite(base.sql, user);
			expect((await lire()).p).toBeNull();
			await base.sql`update users set derniere_visite_le = now() - interval '2 hours' where id = ${user}`;
			const ancienne = (await lire()).d;
			await marquerVisite(base.sql, user);
			const apres = await lire();
			expect(apres.p?.getTime()).toBe(ancienne?.getTime());
			expect(Date.now() - (apres.d?.getTime() ?? 0)).toBeLessThan(5000);
		});
	});
});
