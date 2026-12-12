// Recherche plein texte : articles (tsv), titre et résumé des sujets, sans tenir compte des accents.
import type { Filtres, ResultatRecherche } from '#lib/types';
import { cteBase, cteCandidats } from './base';
import { codeSql, RECHERCHE_MAX, resumeErreur, type Sql } from './commun';
import { chargerLignes } from './lignes';
import { lireSeuils } from './seuils';
import { debutEchappe, surligner, termesDe } from './surlignage';

interface Touche {
	id: number;
	titre: string;
	resume: string | null;
	article: string | null;
}

const SYNTAXE_INVALIDE = '42601';

/**
 * Requête tsquery construite lexème par lexème, chacun entre quotes (`'x':*`) : ce que `unaccent`
 * transforme en opérateur (`⑴` donne `(1)`, `ŉ` donne `ʼn`) reste du texte. `'` et `\` sont retirés.
 */
const tsqueryDe = (sql: Sql, termes: string[]) => sql`(
	select to_tsquery('simple', string_agg(
		'''' || regexp_replace(unaccent_immutable(t), '[''\\\\]', '', 'g') || ''':*', ' & '))
	from unnest(${termes}::text[]) as t)`;

async function toucher(sql: Sql, userId: number, f: Filtres, termes: string[]): Promise<Touche[]> {
	return sql<Touche[]>`
		with ${cteBase(sql, userId, lireSeuils())}, ${cteCandidats(sql, f, true)},
		tq as (select ${tsqueryDe(sql, termes)} as q)
		select c.id::int, s.titre, sj.texte as resume, art.texte as article
		from cand c join sujets s on s.id = c.id cross join tq
		left join lateral (
			select max(ts_rank(a.tsv, tq.q)) as rang,
				(array_agg(a.titre || ' ' || regexp_replace(left(a.contenu, 8000), '<[^>]+>', ' ', 'g')
					order by ts_rank(a.tsv, tq.q) desc))[1] as texte
			from sujet_articles sa join articles a on a.id = sa.article_id
			where sa.sujet_id = c.id and a.tsv @@ tq.q) art on art.rang is not null
		left join lateral (
			select string_agg(p ->> 'phrase', ' ') as texte from jsonb_array_elements(s.resume) p) sj on true
		where art.rang is not null
			or to_tsvector('simple', unaccent_immutable(s.titre || ' ' || coalesce(sj.texte, ''))) @@ tq.q
		order by greatest(coalesce(art.rang, 0),
			ts_rank(to_tsvector('simple', unaccent_immutable(s.titre || ' ' || coalesce(sj.texte, ''))), tq.q) * 2) desc,
			c.activite desc, c.id desc
		limit ${RECHERCHE_MAX}`;
}

/** Une requête que Postgres ne peut pas lire ne donne rien ; toute autre erreur est relancée sans le terme cherché. */
async function toucherSansEchec(sql: Sql, userId: number, f: Filtres, termes: string[]) {
	try {
		return await toucher(sql, userId, f, termes);
	} catch (err) {
		if (codeSql(err) === SYNTAXE_INVALIDE) return [];
		console.error('[recherche] échec', resumeErreur(err));
		// Pas de `cause` : le message d'origine de Postgres peut citer le terme cherché
		// eslint-disable-next-line preserve-caught-error
		throw new Error('Recherche impossible');
	}
}

function fragment(t: Touche, termes: string[]): string {
	for (const texte of [t.resume, t.article, t.titre]) {
		const html = texte ? surligner(texte, termes) : null;
		if (html) return html;
	}
	return debutEchappe(t.titre);
}

/** Les filtres s'appliquent aussi à la recherche ; `f.q` est ignoré, `q` fait foi. */
export async function rechercher(
	sql: Sql,
	userId: number,
	f: Filtres,
	q: string
): Promise<ResultatRecherche[]> {
	const termes = termesDe(q);
	if (!termes.length) return [];
	const touches = await toucherSansEchec(sql, userId, f, termes);
	const lignes = await chargerLignes(
		sql,
		userId,
		touches.map((t) => t.id)
	);
	const parId = new Map(touches.map((t) => [t.id, t]));
	return lignes.flatMap((sujet) => {
		const touche = parId.get(sujet.id);
		return touche ? [{ sujet, surlignage: fragment(touche, termes) }] : [];
	});
}
