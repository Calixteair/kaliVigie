import { afterAll, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { creerBase, DATABASE_URL, type BaseJetable } from '../donnees/bd.testutil';
import {
	chargerSession,
	getDevUser,
	identiteDe,
	resetUserCache,
	revoquerParSub,
	revoquerSessions,
	upsertUser
} from './users';

const sub = `test-${Date.now()}-${Math.random().toString(36).slice(2)}`;
const profil = (over: { email?: string; name?: string; roles?: string[] }) => ({
	sub,
	email: '',
	name: '',
	roles: ['utilisateur'],
	...over
});

describe.skipIf(!DATABASE_URL)('utilisateurs (base réelle)', () => {
	let base: BaseJetable;
	let sql: BaseJetable['sql'];
	beforeAll(async () => {
		base = await creerBase();
		sql = base.sql;
	});
	beforeEach(() => resetUserCache());
	afterAll(async () => base?.fermer());

	it('crée à la première connexion puis met à jour sans doublon', async () => {
		const first = await upsertUser(sql, profil({ email: 'a@b.fr', name: 'Ada' }));
		expect(first.user).toEqual({ id: expect.any(Number), oidcSub: sub, nom: 'Ada', admin: false });
		const second = await upsertUser(sql, profil({ email: 'c@d.fr', name: 'Ada L.' }));
		expect(second.user).toEqual({ ...first.user, nom: 'Ada L.' });
		const [row] = await sql`select email, count(*) over () as n from users where oidc_sub = ${sub}`;
		expect(row).toMatchObject({ email: 'c@d.fr', n: '1' });
	});

	it('garde le nom existant quand les claims sont vides', async () => {
		expect((await upsertUser(sql, profil({}))).user.nom).toBe('Ada L.');
	});

	it('relit le rôle admin à chaque connexion', async () => {
		expect((await upsertUser(sql, profil({ roles: ['utilisateur', 'admin'] }))).user.admin).toBe(
			true
		);
		expect((await upsertUser(sql, profil({}))).user.admin).toBe(false);
	});

	it("l'utilisateur de dev est administrateur", async () => {
		expect((await getDevUser(sql)).admin).toBe(true);
	});

	it('la déconnexion invalide toutes les sessions de la même génération', async () => {
		const etat = await upsertUser(sql, profil({}));
		const identite = identiteDe(etat);
		expect(await chargerSession(sql, identite)).toEqual(etat.user);
		await revoquerSessions(sql, etat.user.id);
		expect(await chargerSession(sql, identite)).toBeNull();
		const neuve = identiteDe(await upsertUser(sql, profil({})));
		expect(neuve.epoch).toBe(identite.epoch + 1);
		expect(await chargerSession(sql, neuve)).not.toBeNull();
	});

	it('un compte qui perd le rôle est révoqué et sans droit admin', async () => {
		const etat = await upsertUser(sql, profil({ roles: ['utilisateur', 'admin'] }));
		await revoquerParSub(sql, sub);
		expect(await chargerSession(sql, identiteDe(etat))).toBeNull();
		const [row] = await sql`select est_admin from users where oidc_sub = ${sub}`;
		expect(row.est_admin).toBe(false);
	});

	it('refuse un cookie dont le sub ne correspond pas, ou un utilisateur supprimé', async () => {
		const etat = await upsertUser(sql, profil({}));
		expect(await chargerSession(sql, { ...identiteDe(etat), oidcSub: 'autre' })).toBeNull();
		expect(await chargerSession(sql, { id: 2_000_000_000, oidcSub: 'x', epoch: 0 })).toBeNull();
	});

	it('met la lecture en cache : une révocation hors processus attend 60 s', async () => {
		const etat = await upsertUser(sql, profil({}));
		const identite = identiteDe(etat);
		await chargerSession(sql, identite);
		await sql`update users set session_epoch = session_epoch + 1 where id = ${etat.user.id}`;
		expect(await chargerSession(sql, identite)).not.toBeNull();
		resetUserCache();
		expect(await chargerSession(sql, identite)).toBeNull();
	});
});
