// Base jetable pour les tests : une base neuve par fichier, avec les vraies migrations appliquées dans l'ordre.
import { randomBytes } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import postgres from 'postgres';
import type { Sql } from './commun';

const MIGRATIONS = fileURLToPath(new URL('../../../../../db/migrations/', import.meta.url));

export const DATABASE_URL = process.env.DATABASE_URL;

function urlVers(base: string, nom: string): string {
	const u = new URL(base);
	u.pathname = `/${nom}`;
	return u.toString();
}

export interface BaseJetable {
	sql: Sql;
	fermer: () => Promise<void>;
}

export async function creerBase(): Promise<BaseJetable> {
	if (!DATABASE_URL) throw new Error('DATABASE_URL absente');
	const nom = `kv_test_${randomBytes(6).toString('hex')}`;
	const admin = postgres(DATABASE_URL, { max: 1 });
	await admin.unsafe(`create database ${nom}`);
	const sql = postgres(urlVers(DATABASE_URL, nom), { max: 5, onnotice: () => {} });
	for (const f of readdirSync(MIGRATIONS)
		.filter((n) => n.endsWith('.sql'))
		.sort()) {
		await sql.unsafe(readFileSync(MIGRATIONS + f, 'utf8'));
	}
	return {
		sql,
		fermer: async () => {
			await sql.end({ timeout: 5 });
			await admin.unsafe(`drop database ${nom} with (force)`);
			await admin.end({ timeout: 5 });
		}
	};
}

export interface SujetGraine {
	titre: string;
	domaines?: string[];
	importance?: number;
	fiabilite?: 'verte' | 'orange' | 'rouge' | null;
	criticite?: string | null;
	concerne?: boolean;
	urgent?: boolean;
	nbInd?: number;
	resume?: { phrase: string; citation: string; article_id: number }[];
	activite?: string;
	avertissement?: string;
	contradiction?: boolean;
	raisons?: string[];
}

/** Ajoute un sujet et un article rattaché ; renvoie les identifiants. */
export async function grainer(
	sql: Sql,
	s: SujetGraine,
	article: { titre?: string; contenu?: string; source?: number } = {}
): Promise<{ sujet: number; article: number }> {
	const [a] = await sql<{ id: number }[]>`
		insert into articles (source_id, url, titre, contenu, empreinte, publie_le, statut)
		values (${article.source ?? 1}, ${'https://x.test/' + randomBytes(6).toString('hex')},
			${article.titre ?? s.titre}, ${article.contenu ?? 'contenu'}, ${randomBytes(4).toString('hex')},
			${s.activite ?? new Date().toISOString()}, 'rattache')
		returning id::int`;
	const resume = (s.resume ?? []).map((p) => ({ ...p, article_id: p.article_id || a.id }));
	const [r] = await sql<{ id: number }[]>`
		insert into sujets (titre, domaines, importance, fiabilite, criticite, concerne, urgent_criticite,
			nb_sources_independantes, resume, resume_verifie, fidelite_controlee, maj_le, dernier_nouveau_le,
			avertissement, relecture_statut, contradiction, criticite_raisons, fiabilite_raisons)
		values (${s.titre}, ${s.domaines ?? ['cyber']}, ${s.importance ?? 0.5}, ${s.fiabilite ?? null},
			${s.criticite ?? null}, ${s.concerne ?? false}, ${s.urgent ?? false}, ${s.nbInd ?? 1},
			${sql.json(resume)}, ${resume.length > 0}, ${resume.length > 0},
			${s.activite ?? new Date().toISOString()}, ${s.activite ?? new Date().toISOString()},
			${s.avertissement ?? null}, ${s.avertissement ? 'probleme' : null}, ${s.contradiction ?? false},
			${sql.json(s.raisons ?? [])}, ${sql.json(['2 sources'])})
		returning id::int`;
	await sql`insert into sujet_articles (sujet_id, article_id) values (${r.id}, ${a.id})`;
	return { sujet: r.id, article: a.id };
}

/** Utilisateur, packs cyber/ia/geopolitique et une source (id 1) d'origine OSINT. */
export async function graineBase(sql: Sql): Promise<{ user: number; autre: number }> {
	for (const p of ['cyber', 'ia', 'geopolitique']) {
		await sql`insert into packs (id, nom, definition) values (${p}, ${p.toUpperCase()}, '{}')`;
	}
	await sql`insert into sources (url, nom, niveau, origine) values ('https://s1.test', 'Source un', 'officiel', 'OSINT')`;
	await sql`insert into sources (url, nom, niveau, origine) values ('https://s2.test', 'Source deux', 'media', null)`;
	const [u1] = await sql<
		{ id: number }[]
	>`insert into users (oidc_sub, nom_affiche) values ('u1', 'Un') returning id::int`;
	const [u2] = await sql<
		{ id: number }[]
	>`insert into users (oidc_sub, nom_affiche) values ('u2', 'Deux') returning id::int`;
	return { user: u1.id, autre: u2.id };
}
