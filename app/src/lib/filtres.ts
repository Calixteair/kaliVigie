// Sérialisation des filtres dans l'URL (clés courtes du contrat P6), côté client et serveur.
import type { Criticite, Fiabilite, Filtres, Periode, Statut, Tri } from './types';

export const FIABILITES: readonly (Fiabilite | 'non_evaluee')[] = [
	'verte',
	'orange',
	'rouge',
	'non_evaluee'
];
export const CRITICITES: readonly Criticite[] = ['critique', 'elevee', 'moyenne', 'faible'];
export const PERIODES: readonly Periode[] = ['jour', '7j', '30j', 'tout', 'visite'];
export const STATUTS: readonly Statut[] = ['a_trier', 'lu', 'plus_tard', 'pas_interesse'];
export const TRIS: readonly Tri[] = ['importance', 'recent'];

export const MAX_Q = 200;
const MAX_LISTE = 50;
const MAX_VALEUR = 100;
const BASCULES = [
	['u', 'urgent'],
	['c', 'concerne'],
	['uc', 'urgentOuConcerne'],
	['v', 'aVerifier'],
	['cv', 'couverture']
] as const;

function liste(brut: string | null): string[] {
	if (!brut) return [];
	const valeurs = brut
		.split(',')
		.map((v) => v.trim())
		.filter((v) => v !== '' && v.length <= MAX_VALEUR);
	return [...new Set(valeurs)].slice(0, MAX_LISTE);
}

function parmi<T extends string>(brut: string | null, permis: readonly T[]): T[] {
	return liste(brut).filter((v): v is T => (permis as readonly string[]).includes(v));
}

function entiers(brut: string | null): number[] {
	return liste(brut)
		.filter((v) => /^[1-9]\d{0,14}$/.test(v))
		.map(Number);
}

function unParmi<T extends string>(brut: string | null, permis: readonly T[]): T | undefined {
	return permis.find((p) => p === brut);
}

/** Lit les filtres d'une URL ; toute valeur inconnue est ignorée. */
export function filtresDepuisUrl(params: URLSearchParams): Filtres {
	const f: Filtres = {};
	const domaines = liste(params.get('d')).filter((d) => /^[a-z0-9_-]{1,40}$/.test(d));
	if (domaines.length) f.domaines = domaines;
	const fiabilite = parmi(params.get('f'), FIABILITES);
	if (fiabilite.length) f.fiabilite = fiabilite;
	for (const [cle, nom] of BASCULES) if (params.get(cle) === '1') f[nom] = true;
	const criticite = parmi(params.get('cr'), CRITICITES);
	if (criticite.length) f.criticite = criticite;
	const periode = unParmi(params.get('p'), PERIODES);
	if (periode && periode !== 'tout') f.periode = periode;
	const statut = parmi(params.get('st'), STATUTS);
	if (statut.length) f.statut = statut;
	const sources = entiers(params.get('src'));
	if (sources.length) f.sources = sources;
	const origines = liste(params.get('o'));
	if (origines.length) f.origines = origines;
	const tri = unParmi(params.get('t'), TRIS);
	if (tri && tri !== 'importance') f.tri = tri;
	const q = params.get('q')?.trim().slice(0, MAX_Q);
	if (q) f.q = q;
	return f;
}

/** Sérialise les filtres (sans « ? »), dans un ordre fixe ; les valeurs par défaut sont omises. */
export function filtresVersUrl(f: Filtres): string {
	const p = new URLSearchParams();
	const ajouter = (cle: string, valeurs: readonly (string | number)[] | undefined) => {
		if (valeurs?.length) p.set(cle, valeurs.join(','));
	};
	ajouter('d', f.domaines);
	ajouter('f', f.fiabilite);
	ajouter('cr', f.criticite);
	if (f.periode && f.periode !== 'tout') p.set('p', f.periode);
	ajouter('st', f.statut);
	ajouter('src', f.sources);
	ajouter('o', f.origines);
	for (const [cle, nom] of BASCULES) if (f[nom]) p.set(cle, '1');
	if (f.tri && f.tri !== 'importance') p.set('t', f.tri);
	if (f.q) p.set('q', f.q);
	return p.toString();
}

/** Normalise un objet de filtres venu d'ailleurs (JSON stocké, formulaire) : passe par l'URL. */
export function filtresNormalises(brut: unknown): Filtres {
	if (typeof brut !== 'object' || brut === null || Array.isArray(brut)) return {};
	const p = new URLSearchParams();
	const o = brut as Record<string, unknown>;
	const liste = (v: unknown) => (Array.isArray(v) ? v.map(String).join(',') : '');
	const texte = (v: unknown) => (typeof v === 'string' ? v : '');
	const pose = (cle: string, v: string) => {
		if (v) p.set(cle, v);
	};
	pose('d', liste(o.domaines));
	pose('f', liste(o.fiabilite));
	pose('cr', liste(o.criticite));
	pose('st', liste(o.statut));
	pose('src', liste(o.sources));
	pose('o', liste(o.origines));
	pose('p', texte(o.periode));
	pose('t', texte(o.tri));
	pose('q', texte(o.q));
	for (const [cle, nom] of BASCULES) if (o[nom] === true) p.set(cle, '1');
	return filtresDepuisUrl(p);
}
