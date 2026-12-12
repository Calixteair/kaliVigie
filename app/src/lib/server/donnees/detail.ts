// Détail d'un sujet : résumé phrase par phrase avec l'article cité, raisons, événements, articles.
import type { ArticleRef, Evenement, PhraseResume, RelectureStatut, SujetDetail } from '#lib/types';
import { iso, type Sql } from './commun';
import { chargerLignes } from './lignes';

interface SujetBrut {
	resume: { phrase?: unknown; citation?: unknown; article_id?: unknown }[];
	resume_verifie: boolean;
	fidelite_controlee: boolean;
	phrases_retirees: number;
	contradiction: boolean;
	relecture_statut: RelectureStatut | null;
	criticite_raisons: string[];
}

interface ArticleBrut {
	id: number;
	titre: string;
	url: string;
	source: string;
	niveau: string;
	origine: string | null;
	date: Date;
	extrait: string;
}

/** Les adresses d'articles viennent de flux externes : seules http et https sont rendues cliquables. */
function urlSure(url: string): string {
	return /^https?:\/\//i.test(url) ? url : '';
}

function enArticle(a: ArticleBrut): ArticleRef {
	return { ...a, url: urlSure(a.url), date: iso(a.date) };
}

function phrases(resume: SujetBrut['resume'], articles: Map<number, ArticleRef>): PhraseResume[] {
	return resume.flatMap((p) => {
		const article = articles.get(Number(p.article_id));
		if (!article || typeof p.phrase !== 'string') return [];
		return [
			{ phrase: p.phrase, citation: typeof p.citation === 'string' ? p.citation : '', article }
		];
	});
}

async function articlesDuSujet(sql: Sql, id: number): Promise<ArticleRef[]> {
	const rows = await sql<ArticleBrut[]>`
		select a.id::int, a.titre, coalesce(a.url_origine, a.url) as url, so.nom as source,
			so.niveau::text as niveau, so.origine, coalesce(a.publie_le, a.collecte_le) as date,
			left(btrim(regexp_replace(regexp_replace(left(a.contenu, 2000), '<[^>]+>', ' ', 'g'),
				'\\s+', ' ', 'g')), 300) as extrait
		from sujet_articles sa join articles a on a.id = sa.article_id
		join sources so on so.id = a.source_id
		where sa.sujet_id = ${id} order by coalesce(a.publie_le, a.collecte_le) desc, a.id desc`;
	return rows.map(enArticle);
}

async function evenementsDuSujet(sql: Sql, id: number): Promise<Evenement[]> {
	const rows = await sql<{ date: Date; type: string; description: string }[]>`
		select cree_le as date, type, description from evenements_sujet
		where sujet_id = ${id} order by cree_le desc, id desc`;
	return rows.map((e) => ({ ...e, date: iso(e.date) }));
}

export async function detailSujet(
	sql: Sql,
	userId: number,
	id: number
): Promise<SujetDetail | null> {
	const [lignes, [brut], articles, evenements] = await Promise.all([
		chargerLignes(sql, userId, [id]),
		sql<SujetBrut[]>`
			select resume, resume_verifie, fidelite_controlee, phrases_retirees::int, contradiction,
				relecture_statut::text as relecture_statut, criticite_raisons
			from sujets where id = ${id}`,
		articlesDuSujet(sql, id),
		evenementsDuSujet(sql, id)
	]);
	const ligne = lignes[0];
	if (!ligne || !brut) return null;
	const parId = new Map(articles.map((a) => [a.id, a]));
	return {
		...ligne,
		resume: phrases(brut.resume, parId),
		resumeVerifie: brut.resume_verifie,
		fideliteControlee: brut.fidelite_controlee,
		phrasesRetirees: brut.phrases_retirees,
		contradiction: brut.contradiction,
		relectureStatut: brut.relecture_statut,
		criticiteRaisons: brut.criticite_raisons,
		evenements,
		articles
	};
}
