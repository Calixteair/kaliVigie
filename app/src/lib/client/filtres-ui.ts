// Opérations pures sur les filtres pour l'interface : bascules, puces actives, liens.
import { filtresVersUrl } from '#lib/filtres';
import type { Filtres, SourceFiltre } from '#lib/types';
import {
	CRITICITES,
	FIABILITE,
	origineEnClair,
	PERIODES,
	STATUTS,
	type CleFiabilite
} from './libelles';

/** Chemin interne du flux (avec requête) : type étroit pour passer par `resolve()`. */
export type Chemin = '/';

export type CleListe = 'domaines' | 'fiabilite' | 'criticite' | 'statut' | 'sources' | 'origines';
export type CleBascule = 'urgent' | 'concerne' | 'urgentOuConcerne' | 'aVerifier' | 'couverture';

export const BASCULES: Record<CleBascule, string> = {
	urgent: 'Urgent seulement',
	concerne: 'Te concerne seulement',
	urgentOuConcerne: 'Urgent ou te concerne',
	aVerifier: 'À vérifier (relecture, contradiction, vérification incomplète)',
	couverture: '2 sources indépendantes ou plus'
};

export interface Puce {
	libelle: string;
	/** Filtres une fois cette puce retirée. */
	sans: Filtres;
}

const sansVide = (f: Filtres): Filtres => {
	const out: Filtres = {};
	for (const [k, v] of Object.entries(f)) {
		if (v === undefined || v === false || (Array.isArray(v) && v.length === 0)) continue;
		if (k === 'periode' && v === 'tout') continue;
		Object.assign(out, { [k]: v });
	}
	return out;
};

export function basculerValeur<K extends CleListe>(
	f: Filtres,
	cle: K,
	valeur: NonNullable<Filtres[K]>[number]
): Filtres {
	const actuel = (f[cle] ?? []) as (typeof valeur)[];
	const suivant = actuel.includes(valeur)
		? actuel.filter((v) => v !== valeur)
		: [...actuel, valeur];
	return sansVide({ ...f, [cle]: suivant });
}

export const basculerOption = (f: Filtres, cle: CleBascule): Filtres =>
	sansVide({ ...f, [cle]: !f[cle] });

export const poserPeriode = (f: Filtres, periode: NonNullable<Filtres['periode']>): Filtres =>
	sansVide({ ...f, periode });

/** Efface tous les filtres, mais garde la façon de trier. */
export const toutEffacer = (f: Filtres): Filtres => sansVide({ tri: f.tri });

export const unSeulDomaine = (f: Filtres, domaine: string | null): Filtres =>
	sansVide({ ...f, domaines: domaine ? [domaine] : [] });

export const avecStatut = (f: Filtres, statut: Filtres['statut']): Filtres =>
	sansVide({ ...f, statut });

/** Lien du flux pour ces filtres, avec un sujet ouvert et une ancre facultatifs. */
export function lienFlux(f: Filtres, sujet: number | null = null, ancre = '', page = 1): Chemin {
	const p = new URLSearchParams(filtresVersUrl(f));
	if (sujet !== null) p.set('s', String(sujet));
	if (page > 1) p.set('page', String(page));
	const requete = p.toString();
	return `/${requete ? `?${requete}` : ''}${ancre}` as Chemin;
}

/** Paramètres propres à la page, jamais recopiés dans l'adresse d'une action. */
const CLE_ANNULABLE = 'annulable';

/**
 * Requête de la page sans clé d'action (`/trier`…) ni repère `annulable` : une clé qui commence par `/`
 * serait prise par SvelteKit pour le nom de l'action visée et détournerait le formulaire.
 */
export function requetePropre(search: string): string {
	const params = new URLSearchParams(search);
	for (const cle of [...params.keys()])
		if (cle.startsWith('/') || cle === CLE_ANNULABLE) params.delete(cle);
	return params.toString();
}

/** Paramètres de la page courante (filtres et sujet ouvert), pour viser une action `?/nom` sans perdre le contexte. */
export function lienAction(search: string, action: string): string {
	const requete = requetePropre(search);
	return `?${requete ? `${requete}&` : ''}/${action}`;
}

const nomSource = (id: number, sources: SourceFiltre[]) =>
	sources.find((s) => s.id === id)?.nom ?? `Source ${id}`;

/** Nombre de filtres actifs, domaines exclus (ils ont leur propre barre). */
export function nbFiltresActifs(f: Filtres): number {
	const listes: CleListe[] = ['fiabilite', 'criticite', 'statut', 'sources', 'origines'];
	const n = listes.reduce((somme, k) => somme + (f[k]?.length ?? 0), 0);
	const options = (Object.keys(BASCULES) as CleBascule[]).filter((k) => f[k]).length;
	return n + options + (f.periode && f.periode !== 'tout' ? 1 : 0);
}

/** Puces amovibles : une par valeur de filtre actif (domaines compris). */
export function puces(f: Filtres, noms: Record<string, string>, sources: SourceFiltre[]): Puce[] {
	const sortie: Puce[] = [];
	const liste = <K extends CleListe>(
		cle: K,
		libelle: (v: NonNullable<Filtres[K]>[number]) => string
	) => {
		for (const v of (f[cle] ?? []) as NonNullable<Filtres[K]>[number][])
			sortie.push({ libelle: libelle(v), sans: basculerValeur(f, cle, v) });
	};
	liste('domaines', (v) => `Domaine : ${noms[v] ?? v}`);
	liste('fiabilite', (v) => FIABILITE[v as CleFiabilite].libelle);
	for (const cle of Object.keys(BASCULES) as CleBascule[])
		if (f[cle])
			sortie.push({ libelle: BASCULES[cle].split(' (')[0], sans: basculerOption(f, cle) });
	liste('criticite', (v) => `Criticité ${CRITICITES[v].toLowerCase()}`);
	if (f.periode && f.periode !== 'tout')
		sortie.push({
			libelle: PERIODES.find(([k]) => k === f.periode)?.[1] ?? f.periode,
			sans: poserPeriode(f, 'tout')
		});
	liste('statut', (v) => STATUTS.find(([k]) => k === v)?.[1] ?? v);
	liste('sources', (v) => `Source : ${nomSource(v, sources)}`);
	liste('origines', (v) => `Origine : ${origineEnClair(v) ?? v}`);
	return sortie;
}
