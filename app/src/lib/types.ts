// Types partagés entre le serveur (requêtes, actions) et l'interface. Contrat : docs/p6-contrat.md.

export type Fiabilite = 'verte' | 'orange' | 'rouge';
export type Criticite = 'critique' | 'elevee' | 'moyenne' | 'faible';
export type Statut = 'a_trier' | 'lu' | 'plus_tard' | 'pas_interesse';
export type Niveau = 'tout' | 'important' | 'majeur';
export type Periode = 'jour' | '7j' | '30j' | 'tout' | 'visite';
export type Tri = 'importance' | 'recent';
export type ActionTri = 'lu' | 'plus_tard' | 'pas_interesse';
export type RelectureStatut = 'non_tire' | 'ok' | 'probleme' | 'echec';

/** Préférences de notification ; `email` vient de Keycloak, `ntfy` dit seulement si un topic existe (jamais le topic). */
export interface PreferencesNotifications {
	email: string | null;
	ntfy: boolean;
	digestMail: boolean;
	alertesUrgentes: boolean;
}

export interface Domaine {
	id: string;
	nom: string;
	niveau: Niveau;
	actif: boolean;
	/** Sujets à trier visibles dans ce domaine (avec les filtres de niveau, sans les autres filtres). */
	compte: number;
}

export interface Nouveau {
	date: string; // ISO 8601
	description: string;
}

export interface SujetLigne {
	id: number;
	titre: string;
	domaines: string[];
	fiabilite: Fiabilite | null;
	fiabiliteRaisons: string[];
	importance: number;
	nbSources: number;
	/** Première phrase du résumé, ou extrait de l'article pour un sujet sans résumé. */
	extrait: string | null;
	/** Source de l'article principal (sujets sans résumé). */
	source: string | null;
	aResume: boolean;
	nouveau: Nouveau | null;
	/** Nouveau depuis la visite précédente de l'utilisateur. */
	depuisVisite: boolean;
	urgent: boolean;
	concerne: boolean;
	criticite: Criticite | null;
	avertissement: string | null;
	/** Avertissement de relecture, contradiction, résumé non vérifié ou fidélité non contrôlée. */
	aVerifier: boolean;
	revendication: boolean;
	statut: Statut;
	derniereActivite: string; // ISO 8601
}

export interface ArticleRef {
	id: number;
	titre: string;
	url: string;
	source: string;
	niveau: string;
	origine: string | null;
	date: string;
	extrait: string;
}

export interface PhraseResume {
	phrase: string;
	citation: string;
	article: ArticleRef;
}

export interface Evenement {
	date: string;
	type: string;
	description: string;
}

export interface SujetDetail extends SujetLigne {
	resume: PhraseResume[];
	resumeVerifie: boolean;
	fideliteControlee: boolean;
	phrasesRetirees: number;
	contradiction: boolean;
	relectureStatut: RelectureStatut | null;
	criticiteRaisons: string[];
	evenements: Evenement[];
	articles: ArticleRef[];
}

export interface Filtres {
	domaines?: string[];
	fiabilite?: (Fiabilite | 'non_evaluee')[];
	urgent?: boolean;
	concerne?: boolean;
	urgentOuConcerne?: boolean;
	criticite?: Criticite[];
	periode?: Periode;
	statut?: Statut[];
	sources?: number[];
	origines?: string[];
	aVerifier?: boolean;
	couverture?: boolean;
	q?: string;
	tri?: Tri;
}

export interface Vue {
	id: number;
	nom: string;
	filtres: Filtres;
	compte: number;
}

export interface SourceFiltre {
	id: number;
	nom: string;
	origine: string | null;
}

export interface Flux {
	sujets: SujetLigne[];
	total: number;
	domaines: Domaine[];
	vues: Vue[];
	sources: SourceFiltre[];
	origines: string[];
	compteurs: { aTrier: number; plusTard: number };
	visitePrecedente: string | null;
}

export interface ResultatRecherche {
	sujet: SujetLigne;
	/** Fragments surlignés : le texte est déjà échappé côté serveur, `<mark>` seul est permis. */
	surlignage: string;
}

export interface ProduitInventaire {
	id: number;
	produit: string;
	alias: string[];
}
