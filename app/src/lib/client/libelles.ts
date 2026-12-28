// Libellés en clair : fiabilité, niveaux, criticité, périodes, statuts. Aucune donnée de démonstration.
import type { Criticite, Fiabilite, Niveau, Periode, Statut } from '#lib/types';

export type CleFiabilite = Fiabilite | 'non_evaluee';

export const FIABILITE: Record<
	CleFiabilite,
	{ libelle: string; gloss: string; classe: string; forme: 'ok' | 'warn' | 'bad' | 'nd' }
> = {
	verte: {
		libelle: 'Fiable',
		classe: 'verte',
		forme: 'ok',
		gloss:
			'Source officielle, ou au moins 3 sources indépendantes dont une officielle ou de référence.'
	},
	orange: {
		libelle: 'À confirmer',
		classe: 'orange',
		forme: 'warn',
		gloss: 'Pas encore assez de recoupements pour conclure : à lire avec prudence.'
	},
	rouge: {
		libelle: 'Fragile',
		classe: 'rouge',
		forme: 'bad',
		gloss: 'Une seule source peu établie, ou des sources qui se contredisent.'
	},
	non_evaluee: {
		libelle: 'Non évaluée',
		classe: 'nd',
		forme: 'nd',
		gloss: "La fiabilité de ce sujet n'a pas encore été calculée."
	}
};

export const NIVEAUX_SOURCE: Record<string, { libelle: string; gloss: string }> = {
	officiel: {
		libelle: 'Officielle',
		gloss: "L'émetteur du fait : autorité, éditeur, texte officiel."
	},
	reference: {
		libelle: 'Référence',
		gloss: 'Reconnue pour la rigueur de ses informations (agence, presse établie).'
	},
	media: { libelle: 'Média', gloss: "Presse ou site d'information." },
	blog: { libelle: 'Blog', gloss: "Avis ou analyse d'un auteur, sans rédaction." },
	communaute: { libelle: 'Communauté', gloss: 'Forum ou agrégateur : à recouper.' }
};

export const NIVEAUX_VEILLE: Record<Niveau, { libelle: string; expl: string }> = {
	tout: { libelle: 'Tout', expl: "Tous les sujets, même ceux qui n'ont qu'une seule source." },
	important: {
		libelle: 'Important',
		expl: 'Les sujets confirmés par plusieurs sources ou par une source officielle.'
	},
	majeur: { libelle: 'Majeur', expl: 'Seulement les sujets très couverts : quelques-uns par jour.' }
};

export const CRITICITES: Record<Criticite, string> = {
	critique: 'Critique',
	elevee: 'Élevée',
	moyenne: 'Moyenne',
	faible: 'Faible'
};

export const PERIODES: [Periode, string][] = [
	['tout', 'Tout'],
	['jour', "Aujourd'hui"],
	['7j', '7 jours'],
	['30j', '30 jours'],
	['visite', 'Depuis ma dernière visite']
];

export const STATUTS: [Statut, string][] = [
	['a_trier', 'Non lus'],
	['lu', 'Lus'],
	['plus_tard', 'Plus tard'],
	['pas_interesse', 'Pas intéressé']
];

/** Descriptions courtes des domaines, par identifiant de pack. */
export const DESCRIPTIONS_DOMAINES: Record<string, string> = {
	cyber: 'Failles exploitées, incidents et avis des autorités.',
	ia: 'Laboratoires, sécurité et alignement, incidents.',
	geopolitique: 'Conflits et diplomatie, avec l’origine de chaque source.',
	reglementation: 'Textes et décisions du numérique, France et Union européenne.',
	fuites: 'Fuites confirmées et revendications, vues par des sources publiques.'
};

const PAYS: Record<string, string> = {
	UA: 'Ukraine',
	RU: 'Russie',
	US: 'États-Unis',
	UK: 'Royaume-Uni',
	QA: 'Qatar',
	FR: 'France',
	CN: 'Chine',
	IL: 'Israël',
	DE: 'Allemagne',
	EU: 'Union européenne'
};

/** « agence d'État UA » devient « Agence d'État, Ukraine ». */
export function origineEnClair(origine: string | null): string | null {
	if (!origine) return null;
	const m = origine.match(/^(.*) ([A-Z]{2})$/);
	if (!m) return origine;
	const type = m[1].charAt(0).toUpperCase() + m[1].slice(1);
	return `${type}, ${PAYS[m[2]] ?? m[2]}`;
}

export const cleFiabilite = (f: Fiabilite | null): CleFiabilite => f ?? 'non_evaluee';

export const NOTIFICATIONS = {
	titre: 'Notifications',
	adresse: 'Les mails sont envoyés à',
	sansEmail: "Aucune adresse mail n'est associée à ton compte : le digest ne peut pas être envoyé.",
	sansCanal:
		"Aucune adresse mail ni canal ntfy n'est associé à ton compte : rien ne peut être envoyé.",
	digest: {
		nom: 'Digest du matin par mail',
		aide: 'Un mail chaque matin avec les nouveaux sujets de tes domaines.'
	},
	alertes: {
		nom: 'Alertes urgentes',
		aide: 'Envoi groupé quand un sujet urgent te concerne, au plus une fois par heure, par ntfy si configuré, sinon par mail.'
	},
	echec: "Le réglage n'a pas pu être enregistré."
};
