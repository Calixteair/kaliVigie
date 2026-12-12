// Fragments SQL partagés : visibilité d'un sujet pour un utilisateur et conditions des filtres.
import type { Filtres } from '#lib/types';
import type { Fragment, Sql } from './commun';
import type { Seuils } from './seuils';

/** Urgent = criticité calculée, ou (sans criticité) une urgence signalée par le tri LLM. */
export const urgentSql = (sql: Sql): Fragment => sql`(s.urgent_criticite or (s.criticite is null
	and exists (select 1 from sujet_articles sa where sa.sujet_id = s.id and sa.urgent)))`;

export const aVerifierSql = (
	sql: Sql
): Fragment => sql`((s.relecture_statut = 'probleme' and s.avertissement is not null)
	or s.contradiction
	or (jsonb_array_length(s.resume) > 0 and (not s.resume_verifie or not s.fidelite_controlee)))`;

/**
 * CTE communes (sans le mot « with ») : `moi` (repère de visite), `reglage` (domaines de l'utilisateur),
 * `su` (sujets actifs avec urgent, statut, activité), `sd` (couples sujet-domaine visibles selon le niveau).
 */
export function cteBase(sql: Sql, userId: number, seuils: Seuils): Fragment {
	return sql`
	moi as (select visite_precedente_le as visite from users where id = ${userId}),
	reglage as (
		select p.id, p.nom, coalesce(up.niveau, 'important') as niveau, coalesce(up.actif, true) as actif
		from packs p left join user_packs up on up.pack_id = p.id and up.user_id = ${userId}),
	statut_fb as (
		select sujet_id, case when bool_or(type = 'archive') then 'pas_interesse'
			when bool_or(type = 'plus_tard') then 'plus_tard' else 'lu' end as statut
		from feedback where user_id = ${userId} group by sujet_id),
	su as (
		select s.id, s.importance, s.fiabilite, s.criticite, s.concerne, s.domaines,
			s.nb_sources_independantes as nb_ind, ${urgentSql(sql)} as urgent,
			coalesce(s.dernier_nouveau_le, s.maj_le) as activite,
			coalesce(fb.statut, 'a_trier') as statut, ${aVerifierSql(sql)} as a_verifier
		from sujets s left join statut_fb fb on fb.sujet_id = s.id where s.etat = 'actif'),
	sd as (
		select su.id as sujet_id, r.id as domaine from su join reglage r on r.id = any(su.domaines)
		where r.actif and (r.niveau = 'tout' or su.urgent or su.importance >=
			case r.niveau when 'important' then ${seuils.important}::real else ${seuils.majeur}::real end))`;
}

const PERIODES_JOURS = { jour: 1, '7j': 7, '30j': 30 } as const;

function conditionPeriode(sql: Sql, periode: Filtres['periode']): Fragment | false {
	if (periode === 'visite') {
		return sql`((select visite from moi) is null or su.activite > (select visite from moi))`;
	}
	if (periode === 'jour' || periode === '7j' || periode === '30j') {
		return sql`su.activite > now() - make_interval(days => ${PERIODES_JOURS[periode]}::int)`;
	}
	return false;
}

function conditionsArticles(sql: Sql, f: Filtres): (Fragment | false)[] {
	const lien = sql`from sujet_articles sa join articles a on a.id = sa.article_id
		join sources so on so.id = a.source_id where sa.sujet_id = su.id`;
	return [
		!!f.sources?.length && sql`exists (select 1 ${lien} and a.source_id = any(${f.sources}))`,
		!!f.origines?.length && sql`exists (select 1 ${lien} and so.origine = any(${f.origines}))`
	];
}

function conditionsDrapeaux(sql: Sql, f: Filtres): (Fragment | false)[] {
	return [
		!!f.urgent && sql`su.urgent`,
		!!f.concerne && sql`su.concerne`,
		!!f.urgentOuConcerne && sql`(su.urgent or su.concerne)`,
		!!f.aVerifier && sql`su.a_verifier`,
		!!f.couverture && sql`su.nb_ind >= 2`
	];
}

function conditionFiabilite(sql: Sql, f: Filtres): Fragment | false {
	if (!f.fiabilite?.length) return false;
	const valeurs = f.fiabilite.filter((v) => v !== 'non_evaluee');
	const sansNote = f.fiabilite.includes('non_evaluee');
	return sql`(su.fiabilite::text = any(${valeurs}) or (${sansNote} and su.fiabilite is null))`;
}

/**
 * Sujets visibles et filtrés (CTE `cand`, à placer après cteBase). Sans filtre de statut, seuls les
 * sujets à trier (`tousStatuts` les garde tous, pour la recherche) ; `nom` permet plusieurs CTE dans une requête ; le filtre de domaine tient compte du niveau réglé pour ce domaine.
 */
export function cteCandidats(sql: Sql, f: Filtres, tousStatuts = false, nom = 'cand'): Fragment {
	const domaines = f.domaines?.length ? sql`and sd.domaine = any(${f.domaines})` : sql``;
	const statuts = f.statut?.length ? f.statut : ['a_trier'];
	const parStatut = tousStatuts && !f.statut?.length ? false : sql`su.statut = any(${statuts})`;
	const conditions = sql`and`.join([
		sql`exists (select 1 from sd where sd.sujet_id = su.id ${domaines})`,
		parStatut,
		conditionFiabilite(sql, f),
		!!f.criticite?.length && sql`su.criticite = any(${f.criticite})`,
		conditionPeriode(sql, f.periode),
		...conditionsDrapeaux(sql, f),
		...conditionsArticles(sql, f)
	]);
	return sql`${sql(nom)} as (select su.* from su where ${conditions})`;
}
