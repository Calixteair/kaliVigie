// Vues enregistrées : filtres nommés, toujours limités à leur propriétaire.
import { filtresNormalises } from '#lib/filtres';
import type { Filtres, Vue } from '#lib/types';
import { codeSql, ErreurValidation, type Sql } from './commun';

export const VUES_MAX = 20;
export const NOM_VUE_MAX = 60;
const VIOLATION_UNICITE = '23505';

function nomValide(brut: string): string {
	const nom = brut.trim();
	if (!nom || nom.length > NOM_VUE_MAX) {
		throw new ErreurValidation(`Le nom d'une vue fait de 1 à ${NOM_VUE_MAX} caractères.`);
	}
	return nom;
}

const estDoublon = (err: unknown): boolean => codeSql(err) === VIOLATION_UNICITE;

/** Vues de l'utilisateur dans leur ordre, avec le compte calculé par `compter`. */
export async function listerVues(
	sql: Sql,
	userId: number,
	compter: (filtres: Filtres[]) => Promise<number[]>
): Promise<Vue[]> {
	const rows = await sql<{ id: number; nom: string; filtres: unknown }[]>`
		select id::int, nom, filtres from vues where user_id = ${userId} order by position, id`;
	const filtres = rows.map((r) => filtresNormalises(r.filtres));
	const comptes = await compter(filtres);
	return rows.map((r, i) => ({
		id: r.id,
		nom: r.nom,
		filtres: filtres[i],
		compte: comptes[i] ?? 0
	}));
}

/** Crée une vue ; un nom déjà pris remplace les filtres de la vue existante. Renvoie son identifiant. */
export async function enregistrerVue(
	sql: Sql,
	userId: number,
	nom: string,
	filtres: unknown
): Promise<number> {
	const propre = nomValide(nom);
	const normalises = filtresNormalises(filtres);
	const [{ n }] = await sql<{ n: number }[]>`
		select count(*)::int as n from vues where user_id = ${userId} and nom <> ${propre}`;
	if (n >= VUES_MAX) throw new ErreurValidation(`Au plus ${VUES_MAX} vues enregistrées.`);
	const [r] = await sql<{ id: number }[]>`
		insert into vues (user_id, nom, filtres, position)
		values (${userId}, ${propre}, ${sql.json(normalises)},
			(select coalesce(max(position), 0) + 1 from vues where user_id = ${userId}))
		on conflict (user_id, nom) do update set filtres = excluded.filtres
		returning id::int`;
	return r.id;
}

/** Vrai si la vue appartient bien à l'utilisateur. */
export async function renommerVue(
	sql: Sql,
	userId: number,
	id: number,
	nom: string
): Promise<boolean> {
	const propre = nomValide(nom);
	try {
		const r = await sql`update vues set nom = ${propre} where id = ${id} and user_id = ${userId}`;
		return r.count > 0;
	} catch (err) {
		if (estDoublon(err)) throw new ErreurValidation('Une vue porte déjà ce nom.');
		throw err;
	}
}

export async function supprimerVue(sql: Sql, userId: number, id: number): Promise<boolean> {
	const r = await sql`delete from vues where id = ${id} and user_id = ${userId}`;
	return r.count > 0;
}
