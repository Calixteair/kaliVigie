// Flux de sujets : requête principale à CTE, plus quelques requêtes annexes (domaines, sources, vues).
import type { Domaine, Filtres, Flux, SourceFiltre } from '#lib/types';
import { cteBase, cteCandidats } from './base';
import { iso, PAGE_TAILLE, type Sql } from './commun';
import { chargerLignes } from './lignes';
import { lireSeuils, type Seuils } from './seuils';
import { listerVues } from './vues';

interface Page {
	ids: number[];
	total: number;
}

function ordre(sql: Sql, tri: Filtres['tri']) {
	return tri === 'recent'
		? sql`activite desc, id desc`
		: sql`urgent desc, (activite > (select visite from moi)) desc nulls last, importance desc, activite desc, id desc`;
}

async function pageDeSujets(
	sql: Sql,
	userId: number,
	f: Filtres,
	page: number,
	seuils: Seuils
): Promise<Page> {
	const rows = await sql<{ id: number; total: number }[]>`
		with ${cteBase(sql, userId, seuils)}, ${cteCandidats(sql, f)}
		select id::int, count(*) over ()::int as total from cand
		order by ${ordre(sql, f.tri)} limit ${PAGE_TAILLE} offset ${(page - 1) * PAGE_TAILLE}`;
	return { ids: rows.map((r) => r.id), total: rows[0]?.total ?? 0 };
}

/** Domaines de l'utilisateur, avec le nombre de sujets à trier visibles (niveaux seulement). */
export async function domainesAvecCompte(
	sql: Sql,
	userId: number,
	seuils: Seuils = lireSeuils()
): Promise<Domaine[]> {
	return sql<Domaine[]>`
		with ${cteBase(sql, userId, seuils)}
		select r.id, r.nom, r.niveau::text as niveau, r.actif, count(su.id)::int as compte
		from reglage r
		left join sd on sd.domaine = r.id
		left join su on su.id = sd.sujet_id and su.statut = 'a_trier'
		group by r.id, r.nom, r.niveau, r.actif order by r.nom`;
}

async function compteurs(sql: Sql, userId: number, seuils: Seuils) {
	const [r] = await sql<{ a_trier: number; plus_tard: number }[]>`
		with ${cteBase(sql, userId, seuils)}
		select count(*) filter (where statut = 'a_trier')::int as a_trier,
			count(*) filter (where statut = 'plus_tard')::int as plus_tard
		from su where exists (select 1 from sd where sd.sujet_id = su.id)`;
	return { aTrier: r?.a_trier ?? 0, plusTard: r?.plus_tard ?? 0 };
}

async function sourcesDisponibles(sql: Sql) {
	const sources = await sql<SourceFiltre[]>`
		select so.id::int, so.nom, so.origine from sources so
		where so.actif and exists (select 1 from articles a where a.source_id = so.id and a.statut = 'rattache')
		order by lower(so.nom)`;
	const origines = [...new Set(sources.flatMap((s) => (s.origine ? [s.origine] : [])))].sort(
		(a, b) => a.localeCompare(b, 'fr')
	);
	return { sources: [...sources], origines };
}

/** Nombre de sujets à trier pour chaque jeu de filtres (comptes des vues), en une seule requête. */
export async function compter(
	sql: Sql,
	userId: number,
	filtres: Filtres[],
	seuils: Seuils = lireSeuils()
): Promise<number[]> {
	if (!filtres.length) return [];
	const noms = filtres.map((_, i) => `cand_${i}`);
	const candidats = filtres.map((f, i) => cteCandidats(sql, f, false, noms[i]));
	const comptes = noms.map(
		(nom, i) => sql`select ${i}::int as i, count(*)::int as n from ${sql(nom)}`
	);
	const rows = await sql<{ i: number; n: number }[]>`
		with ${cteBase(sql, userId, seuils)}, ${sql`,`.join(candidats)}
		${sql`union all`.join(comptes)}`;
	const parIndice = new Map(rows.map((r) => [r.i, r.n]));
	return noms.map((_, i) => parIndice.get(i) ?? 0);
}

async function visitePrecedente(sql: Sql, userId: number): Promise<string | null> {
	const [r] = await sql<{ v: Date | null }[]>`
		select visite_precedente_le as v from users where id = ${userId}`;
	return r?.v ? iso(r.v) : null;
}

export async function flux(
	sql: Sql,
	userId: number,
	filtres: Filtres,
	page: number
): Promise<Flux> {
	const seuils = lireSeuils();
	const [pageIds, domaines, cptr, dispo, vues, visite] = await Promise.all([
		pageDeSujets(sql, userId, filtres, Math.max(1, page), seuils),
		domainesAvecCompte(sql, userId, seuils),
		compteurs(sql, userId, seuils),
		sourcesDisponibles(sql),
		listerVues(sql, userId, (fs) => compter(sql, userId, fs, seuils)),
		visitePrecedente(sql, userId)
	]);
	const sujets = await chargerLignes(sql, userId, pageIds.ids);
	return {
		sujets,
		total: pageIds.total,
		domaines,
		vues,
		sources: dispo.sources,
		origines: dispo.origines,
		compteurs: cptr,
		visitePrecedente: visite
	};
}
