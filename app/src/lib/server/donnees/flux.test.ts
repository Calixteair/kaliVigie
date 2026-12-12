import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import type { Filtres } from '#lib/types';
import { creerBase, DATABASE_URL, grainer, graineBase, type BaseJetable } from './bd.testutil';
import { detailSujet } from './detail';
import { flux } from './flux';
import { rechercher } from './recherche';

const joursAvant = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString();

describe.skipIf(!DATABASE_URL)('flux, détail et recherche (Postgres)', () => {
	let base: BaseJetable;
	let user = 0;
	let autre = 0;
	const id: Record<string, number> = {};

	const titres = async (f: Filtres = {}, u = user) =>
		(await flux(base.sql, u, f, 1)).sujets.map((s) => s.titre);

	beforeAll(async () => {
		base = await creerBase();
		const { sql } = base;
		({ user, autre } = await graineBase(sql));
		const defs = {
			A: grainer(sql, {
				titre: 'A Faille Fortinet',
				importance: 0.9,
				fiabilite: 'verte',
				urgent: true,
				criticite: 'critique',
				concerne: true,
				nbInd: 3,
				resume: [
					{ phrase: 'Une faille critique est exploitée.', citation: 'faille', article_id: 0 }
				]
			}),
			B: grainer(sql, { titre: 'B Mineur', importance: 0.1 }),
			C: grainer(
				sql,
				{
					titre: 'C Modèle ouvert',
					domaines: ['ia'],
					importance: 0.5,
					fiabilite: 'orange',
					avertissement: 'Source unique',
					criticite: 'faible'
				},
				{ source: 2 }
			),
			D: grainer(sql, {
				titre: 'D Conflit',
				domaines: ['geopolitique'],
				importance: 0.8,
				fiabilite: 'rouge',
				nbInd: 2
			}),
			E: grainer(sql, {
				titre: 'E Fuite revendiquée',
				importance: 0.6,
				contradiction: true,
				raisons: ['Revendication non confirmée'],
				criticite: 'moyenne'
			}),
			F: grainer(sql, { titre: 'F Ancien', importance: 0.6, activite: joursAvant(40) }),
			G: grainer(
				sql,
				{ titre: 'G Un été de pannes', importance: 0.5, activite: joursAvant(3) },
				{ contenu: 'Les pannes de l’été <script>alert(1)</script> continuent' }
			)
		};
		for (const [k, p] of Object.entries(defs)) id[k] = (await p).sujet;
	});

	afterAll(async () => base?.fermer());

	it('niveau important par défaut : le sujet faible est masqué', async () => {
		const t = await titres();
		expect(t).not.toContain('B Mineur');
		expect(t).toHaveLength(6);
	});

	it("tri importance : urgent d'abord, puis importance", async () => {
		const t = await titres();
		expect(t[0]).toBe('A Faille Fortinet');
		expect(t.slice(1, 3)).toEqual(['D Conflit', 'E Fuite revendiquée']);
	});

	it('tri récent', async () => {
		const t = await titres({ tri: 'recent' });
		expect(t.at(-1)).toBe('F Ancien');
		expect(t[0]).not.toBe('F Ancien');
	});

	it('niveaux tout et majeur selon user_packs, un urgent reste visible', async () => {
		const { sql } = base;
		await sql`insert into user_packs (user_id, pack_id, niveau) values (${user}, 'cyber', 'tout')`;
		expect(await titres()).toContain('B Mineur');
		await sql`update user_packs set niveau = 'majeur' where user_id = ${user} and pack_id = 'cyber'`;
		const t = await titres();
		expect(t).toContain('A Faille Fortinet');
		expect(t).not.toContain('E Fuite revendiquée');
		await sql`update user_packs set actif = false where user_id = ${user} and pack_id = 'cyber'`;
		expect(await titres()).toEqual(['D Conflit', 'C Modèle ouvert']);
		await sql`delete from user_packs where user_id = ${user}`;
	});

	it('un autre utilisateur a ses propres réglages', async () => {
		await base.sql`insert into user_packs (user_id, pack_id, actif) values (${autre}, 'ia', false)`;
		expect(await titres({}, autre)).not.toContain('C Modèle ouvert');
		expect(await titres()).toContain('C Modèle ouvert');
	});

	it.each([
		['domaines', { domaines: ['ia'] }, ['C Modèle ouvert']],
		['fiabilité', { fiabilite: ['verte', 'rouge'] }, ['A Faille Fortinet', 'D Conflit']],
		[
			'fiabilité non évaluée',
			{ fiabilite: ['non_evaluee'] },
			['E Fuite revendiquée', 'G Un été de pannes', 'F Ancien']
		],
		['urgent', { urgent: true }, ['A Faille Fortinet']],
		['concerne', { concerne: true }, ['A Faille Fortinet']],
		['urgent ou concerne', { urgentOuConcerne: true }, ['A Faille Fortinet']],
		['criticité', { criticite: ['faible', 'moyenne'] }, ['E Fuite revendiquée', 'C Modèle ouvert']],
		[
			'période jour',
			{ periode: 'jour' },
			['A Faille Fortinet', 'C Modèle ouvert', 'D Conflit', 'E Fuite revendiquée']
		],
		[
			'période 7j',
			{ periode: '7j' },
			[
				'A Faille Fortinet',
				'D Conflit',
				'E Fuite revendiquée',
				'C Modèle ouvert',
				'G Un été de pannes'
			]
		],
		[
			'origines',
			{ origines: ['OSINT'] },
			['A Faille Fortinet', 'D Conflit', 'E Fuite revendiquée', 'G Un été de pannes', 'F Ancien']
		],
		['à vérifier', { aVerifier: true }, ['E Fuite revendiquée', 'C Modèle ouvert']],
		['couverture', { couverture: true }, ['A Faille Fortinet', 'D Conflit']]
	] as [string, Filtres, string[]][])('filtre %s', async (_nom, f, attendu) => {
		expect([...(await titres(f))].sort()).toEqual([...attendu].sort());
	});

	it('filtre sources', async () => {
		expect(await titres({ sources: [2] })).toEqual(['C Modèle ouvert']);
	});

	it('sources et origines disponibles', async () => {
		const r = await flux(base.sql, user, {}, 1);
		expect(r.sources.map((s) => s.nom)).toEqual(['Source deux', 'Source un']);
		expect(r.origines).toEqual(['OSINT']);
	});

	it('champs de la ligne : urgent, revendication, aVerifier, extrait, source', async () => {
		const r = await flux(base.sql, user, {}, 1);
		const parTitre = Object.fromEntries(r.sujets.map((s) => [s.titre, s]));
		expect(parTitre['A Faille Fortinet']).toMatchObject({
			urgent: true,
			aResume: true,
			extrait: 'Une faille critique est exploitée.',
			source: null,
			nbSources: 3
		});
		expect(parTitre['E Fuite revendiquée']).toMatchObject({
			revendication: true,
			aVerifier: true,
			statut: 'a_trier'
		});
		expect(parTitre['C Modèle ouvert']).toMatchObject({
			aResume: false,
			source: 'Source deux',
			extrait: 'contenu',
			avertissement: 'Source unique'
		});
	});

	it('urgence portée par le tri LLM seulement sans criticité', async () => {
		const { sql } = base;
		await sql`update sujet_articles set urgent = true where sujet_id in (${id.C}, ${id.D})`;
		await sql`update sujets set criticite = 'faible' where id = ${id.D}`;
		const urgents = (await flux(sql, user, { urgent: true }, 1)).sujets.map((s) => s.titre);
		expect(urgents).not.toContain('D Conflit');
		await sql`update sujets set criticite = null where id = ${id.D}`;
		expect((await flux(sql, user, { urgent: true }, 1)).sujets.map((s) => s.titre)).toContain(
			'D Conflit'
		);
		await sql`update sujet_articles set urgent = false`;
	});

	it('statut issu de feedback, sans filtre seuls les sujets à trier', async () => {
		const { sql } = base;
		await sql`insert into feedback (user_id, sujet_id, type) values (${user}, ${id.C}, 'lu'), (${user}, ${id.D}, 'plus_tard'), (${user}, ${id.E}, 'lu'), (${user}, ${id.E}, 'archive')`;
		expect(await titres()).not.toContain('D Conflit');
		const r = await flux(sql, user, {}, 1);
		expect(r.compteurs.plusTard).toBe(1);
		expect(r.compteurs.aTrier).toBe(r.total);
		expect(await titres({ statut: ['lu'] })).toEqual(['C Modèle ouvert']);
		expect(await titres({ statut: ['plus_tard'] })).toEqual(['D Conflit']);
		expect(await titres({ statut: ['pas_interesse'] })).toEqual(['E Fuite revendiquée']);
		expect((await flux(sql, autre, {}, 1)).compteurs.plusTard).toBe(0);
		await sql`delete from feedback`;
	});

	it('compteurs par domaine (sujets à trier, niveaux seulement)', async () => {
		const r = await flux(base.sql, user, { domaines: ['ia'] }, 1);
		const compte = Object.fromEntries(r.domaines.map((d) => [d.id, d.compte]));
		expect(compte).toEqual({ cyber: 4, geopolitique: 1, ia: 1 });
		expect(r.domaines.find((d) => d.id === 'cyber')).toMatchObject({
			niveau: 'important',
			actif: true
		});
	});

	it('depuisVisite et période « visite » suivent visite_precedente_le', async () => {
		const { sql } = base;
		expect((await flux(sql, user, {}, 1)).visitePrecedente).toBeNull();
		expect((await flux(sql, user, {}, 1)).sujets.some((s) => s.depuisVisite)).toBe(false);
		await sql`update users set visite_precedente_le = ${joursAvant(10)} where id = ${user}`;
		const r = await flux(sql, user, { periode: 'visite' }, 1);
		expect(r.sujets.every((s) => s.depuisVisite)).toBe(true);
		expect(r.sujets.map((s) => s.titre)).not.toContain('F Ancien');
		const ordre = (await flux(sql, user, {}, 1)).sujets.map((s) => s.depuisVisite);
		expect(ordre.indexOf(false)).toBeGreaterThan(ordre.lastIndexOf(true) - 1);
		await sql`update users set visite_precedente_le = null where id = ${user}`;
	});

	it('pagination par 50', async () => {
		const { sql } = base;
		await sql`insert into sujets (titre, domaines, importance)
			select 'P' || g, '{geopolitique}', 0.5 from generate_series(1, 60) g`;
		const p1 = await flux(sql, user, { domaines: ['geopolitique'] }, 1);
		const p2 = await flux(sql, user, { domaines: ['geopolitique'] }, 2);
		expect([p1.sujets.length, p2.sujets.length, p1.total]).toEqual([50, 11, 61]);
		expect(new Set([...p1.sujets, ...p2.sujets].map((s) => s.id)).size).toBe(61);
		await sql`delete from sujets where titre like 'P%'`;
	});

	it('détail : résumé avec article cité, événements, articles', async () => {
		const { sql } = base;
		await sql`insert into evenements_sujet (sujet_id, type, description) values (${id.A}, 'nouveau', 'Nouveau correctif')`;
		const d = await detailSujet(sql, user, id.A);
		expect(d?.resume[0]).toMatchObject({
			phrase: 'Une faille critique est exploitée.',
			citation: 'faille'
		});
		expect(d?.resume[0].article.source).toBe('Source un');
		expect(d?.evenements[0].description).toBe('Nouveau correctif');
		expect(d?.articles).toHaveLength(1);
		expect(d?.nouveau?.description).toBe('Nouveau correctif');
		expect(await detailSujet(sql, user, 999999)).toBeNull();
	});

	it('détail : une adresse non http est neutralisée', async () => {
		const { sql } = base;
		await sql`update articles set url_origine = 'javascript:alert(1)' where id = (select article_id from sujet_articles where sujet_id = ${id.A})`;
		expect((await detailSujet(sql, user, id.A))?.articles[0].url).toBe('');
	});

	it('recherche insensible aux accents, avec surlignage', async () => {
		const r = await rechercher(base.sql, user, {}, 'ete');
		expect(r.map((x) => x.sujet.titre)).toEqual(['G Un été de pannes']);
		expect(r[0].surlignage).toContain('<mark>été</mark>');
	});

	it('recherche : balises retirées, le reste est échappé, <script> compris', async () => {
		const r = await rechercher(base.sql, user, {}, 'continuent');
		expect(r[0].surlignage).not.toContain('<script');
		expect(r[0].surlignage.replace(/<\/?mark>/g, '')).not.toMatch(/[<>]/);
	});

	it('recherche : titre, résumé, préfixe, filtres et visibilité', async () => {
		const { sql } = base;
		expect((await rechercher(sql, user, {}, 'fortin')).map((x) => x.sujet.titre)).toEqual([
			'A Faille Fortinet'
		]);
		expect((await rechercher(sql, user, {}, 'exploitée')).map((x) => x.sujet.titre)).toEqual([
			'A Faille Fortinet'
		]);
		expect(await rechercher(sql, user, { domaines: ['ia'] }, 'fortinet')).toEqual([]);
		expect(await rechercher(sql, user, {}, 'mineur')).toEqual([]);
		expect(await rechercher(sql, user, {}, '  !! ')).toEqual([]);
		expect(await rechercher(sql, user, {}, "a'; drop table sujets; --")).toEqual([]);
	});

	it('recherche : les caractères que unaccent transforme en opérateurs ne font plus échouer', async () => {
		for (const q of ['ŉ', 'ʼ', '⑴', 'ː', 'a⑴b', 'ŉx', '⑴ ŉ ː', 'a\\b', "l'été"]) {
			await expect(rechercher(base.sql, user, {}, q)).resolves.toBeInstanceOf(Array);
		}
	});

	it('recherche : extrait débalisé, sans le HTML du flux', async () => {
		await grainer(
			base.sql,
			{ titre: 'H Balises' },
			{ contenu: '<p>un <b>zorglub</b> <a href="http://x.test/zz">lien</a></p>' }
		);
		const r = await rechercher(base.sql, user, {}, 'zorglub');
		expect(r).toHaveLength(1);
		expect(r[0].surlignage).toContain('<mark>zorglub</mark>');
		expect(r[0].surlignage.replace(/<\/?mark>/g, '')).not.toMatch(/[<>&]|href/);
	});

	it('recherche : une erreur ne laisse pas le terme dans les logs', async () => {
		const erreurs: unknown[][] = [];
		const spy = vi.spyOn(console, 'error').mockImplementation((...args) => void erreurs.push(args));
		const casse = { ...base.sql, then: undefined } as unknown as typeof base.sql;
		const faux = new Proxy(casse, {
			apply: () => Promise.reject(Object.assign(new Error('secret-terme'), { code: '57014' }))
		});
		await expect(rechercher(faux, user, {}, 'secret-terme')).rejects.toThrow(
			'Recherche impossible'
		);
		spy.mockRestore();
		expect(JSON.stringify(erreurs)).not.toContain('secret');
	});
});
