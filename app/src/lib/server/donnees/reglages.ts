// Réglages : niveau et activation des domaines, notifications, inventaire global des produits suivis.
import type { Niveau, PreferencesNotifications, ProduitInventaire } from '#lib/types';
import { ErreurValidation, type Sql } from './commun';
import { domainesAvecCompte } from './flux';

export { domainesAvecCompte as domainesUtilisateur };

export const NIVEAUX: readonly Niveau[] = ['tout', 'important', 'majeur'];
export const PRODUIT_MIN = 3;
export const PRODUIT_MAX = 100;
export const ALIAS_MAX = 20;
export const INVENTAIRE_MAX = 500;

/** Vrai si le domaine existe ; une ligne `user_packs` est créée ou mise à jour. */
export async function majDomaine(
	sql: Sql,
	userId: number,
	pack: string,
	actif: boolean,
	niveau: Niveau
): Promise<boolean> {
	if (!NIVEAUX.includes(niveau)) throw new ErreurValidation('Niveau inconnu.');
	const r = await sql`
		insert into user_packs (user_id, pack_id, niveau, actif)
		select ${userId}, id, ${niveau}::niveau_veille, ${actif} from packs where id = ${pack}
		on conflict (user_id, pack_id) do update set niveau = excluded.niveau, actif = excluded.actif`;
	return r.count > 0;
}

/** Préférences de notification ; `null` si l'utilisateur n'existe pas. Le topic ntfy ne sort jamais d'ici. */
export async function preferencesNotifications(
	sql: Sql,
	userId: number
): Promise<PreferencesNotifications | null> {
	const [ligne] = await sql<PreferencesNotifications[]>`
		select nullif(trim(email), '') as email, (ntfy_topic is not null) as ntfy,
			digest_mail as "digestMail", alertes_urgentes as "alertesUrgentes"
		from users where id = ${userId}`;
	return ligne ?? null;
}

/** Réglages de notification modifiables, un à la fois (liste fermée : le nom de colonne n'est jamais celui du client). */
export const CHAMPS_NOTIFICATIONS = ['digest_mail', 'alertes_urgentes'] as const;
export type ChampNotification = (typeof CHAMPS_NOTIFICATIONS)[number];

/** Vrai si l'utilisateur existe ; ne change que le champ donné, sur sa propre ligne. */
export async function majNotifications(
	sql: Sql,
	userId: number,
	champ: ChampNotification,
	valeur: boolean
): Promise<boolean> {
	const r =
		champ === 'digest_mail'
			? await sql`update users set digest_mail = ${valeur} where id = ${userId}`
			: await sql`update users set alertes_urgentes = ${valeur} where id = ${userId}`;
	return r.count > 0;
}

export async function inventaire(sql: Sql): Promise<ProduitInventaire[]> {
	return [
		...(await sql<ProduitInventaire[]>`
			select id::int, produit, alias from inventaire where user_id is null order by lower(produit)`)
	];
}

/** Mêmes règles que le CLI du worker : nom et alias de 3 à 100 caractères, alias sans doublon. */
export function nomValide(brut: string, libelle: string): string {
	const nom = brut.trim();
	if (nom.length < PRODUIT_MIN || nom.length > PRODUIT_MAX) {
		throw new ErreurValidation(
			`${libelle} : de ${PRODUIT_MIN} à ${PRODUIT_MAX} caractères (ajoute un alias explicite pour un nom plus court).`
		);
	}
	return nom;
}

export function aliasValides(brut: readonly string[]): string[] {
	const vus = new Map<string, string>();
	for (const a of brut) {
		const propre = a.trim();
		if (propre) vus.set(propre.toLowerCase(), vus.get(propre.toLowerCase()) ?? propre);
	}
	if (vus.size > ALIAS_MAX) throw new ErreurValidation(`Au plus ${ALIAS_MAX} alias.`);
	return [...vus.values()].map((a) => nomValide(a, `Alias « ${a.slice(0, 20)} »`));
}

/** Ajoute un produit global, ou remplace les alias s'il existe déjà (sans tenir compte de la casse). */
export async function ajouterProduit(
	sql: Sql,
	produit: string,
	alias: readonly string[]
): Promise<void> {
	const nom = nomValide(produit, 'Produit');
	const liste = aliasValides(alias);
	const [{ n }] = await sql<{ n: number }[]>`
		select count(*)::int as n from inventaire where user_id is null`;
	if (n >= INVENTAIRE_MAX) throw new ErreurValidation('Inventaire plein.');
	await sql`
		insert into inventaire (user_id, produit, alias) values (null, ${nom}, ${liste})
		on conflict (coalesce(user_id, 0), lower(produit)) do update set alias = excluded.alias`;
}

/** Vrai si le produit global existait. */
export async function retirerProduit(sql: Sql, id: number): Promise<boolean> {
	const r = await sql`delete from inventaire where id = ${id} and user_id is null`;
	return r.count > 0;
}
