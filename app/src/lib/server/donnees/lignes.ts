// Lignes du flux : un sujet complété par son statut, son urgence et ses extraits, en une requête.
import type { Criticite, Fiabilite, SujetLigne, Statut } from '#lib/types';
import { aVerifierSql, urgentSql } from './base';
import { iso, type Sql } from './commun';

const REVENDICATION = 'Revendication non confirmée';
const EXTRAIT_MAX = 300;

interface LigneBrute {
	id: number;
	titre: string;
	domaines: string[];
	fiabilite: Fiabilite | null;
	raisons: string[];
	importance: number;
	nb: number;
	a_resume: boolean;
	phrase: string | null;
	extrait_article: string | null;
	source: string | null;
	nouveau_date: Date | null;
	nouveau_description: string | null;
	activite: Date;
	depuis_visite: boolean;
	urgent: boolean;
	concerne: boolean;
	criticite: Criticite | null;
	avertissement: string | null;
	a_verifier: boolean;
	revendication: boolean;
	statut: Statut;
}

function enLigne(r: LigneBrute): SujetLigne {
	return {
		id: r.id,
		titre: r.titre,
		domaines: r.domaines,
		fiabilite: r.fiabilite,
		fiabiliteRaisons: r.raisons,
		importance: r.importance,
		nbSources: r.nb,
		extrait: r.phrase ?? r.extrait_article,
		source: r.a_resume ? null : r.source,
		aResume: r.a_resume,
		nouveau:
			r.nouveau_date && r.nouveau_description
				? { date: iso(r.nouveau_date), description: r.nouveau_description }
				: null,
		depuisVisite: r.depuis_visite,
		urgent: r.urgent,
		concerne: r.concerne,
		criticite: r.criticite,
		avertissement: r.avertissement,
		aVerifier: r.a_verifier,
		revendication: r.revendication,
		statut: r.statut,
		derniereActivite: iso(r.activite)
	};
}

/** Lignes des sujets demandés, dans l'ordre des identifiants ; un identifiant inconnu est absent. */
export async function chargerLignes(
	sql: Sql,
	userId: number,
	ids: readonly number[]
): Promise<SujetLigne[]> {
	if (!ids.length) return [];
	const rows = await sql<LigneBrute[]>`
		select s.id::int, s.titre, s.domaines, s.fiabilite::text as fiabilite,
			s.fiabilite_raisons as raisons, s.importance, s.nb_sources_independantes::int as nb,
			jsonb_array_length(s.resume) > 0 as a_resume, s.resume -> 0 ->> 'phrase' as phrase,
			art.extrait as extrait_article, art.source, ev.cree_le as nouveau_date,
			ev.description as nouveau_description, coalesce(s.dernier_nouveau_le, s.maj_le) as activite,
			coalesce(s.dernier_nouveau_le, s.maj_le) > u.visite_precedente_le as depuis_visite,
			${urgentSql(sql)} as urgent, s.concerne, s.criticite, s.avertissement,
			${aVerifierSql(sql)} as a_verifier,
			s.criticite_raisons @> to_jsonb(${REVENDICATION}::text) as revendication,
			coalesce(fb.statut, 'a_trier') as statut
		from sujets s
		join users u on u.id = ${userId}
		left join lateral (
			select case when bool_or(f.type = 'archive') then 'pas_interesse'
				when bool_or(f.type = 'plus_tard') then 'plus_tard' else 'lu' end as statut
			from feedback f where f.user_id = ${userId} and f.sujet_id = s.id having count(*) > 0) fb on true
		left join lateral (
			select e.cree_le, e.description from evenements_sujet e
			where e.sujet_id = s.id and e.type = 'nouveau' order by e.cree_le desc limit 1) ev on true
		left join lateral (
			select so.nom as source, nullif(left(btrim(regexp_replace(regexp_replace(
				left(a.contenu, 2000), '<[^>]+>', ' ', 'g'), '\\s+', ' ', 'g')), ${EXTRAIT_MAX}), '') as extrait
			from sujet_articles sa join articles a on a.id = sa.article_id
			join sources so on so.id = a.source_id where sa.sujet_id = s.id
			order by so.primaire desc, a.publie_le desc nulls last limit 1) art on true
		where s.id = any(${ids})`;
	const parId = new Map(rows.map((r) => [r.id, enLigne(r)]));
	return ids.flatMap((id) => parId.get(id) ?? []);
}
