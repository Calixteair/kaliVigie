import * as env from '$app/env/private';

/** Variables Keycloak et session (obligatoires en production, sauf contournement de dev). */
export interface KeycloakConfig {
	issuer: string;
	clientId: string;
	clientSecret: string;
	sessionSecret: string;
}

export interface AppConfig {
	databaseUrl: string;
	keycloak: KeycloakConfig;
	/** Connexion automatique d'un utilisateur local : jamais en production. */
	devAuthBypass: boolean;
	production: boolean;
	/** Importance minimale d'un sujet « important » puis « majeur » (mêmes valeurs que le worker). */
	seuilImportant: number;
	seuilMajeur: number;
}

export type RawEnv = Record<string, string | undefined>;

const MIN_SESSION_SECRET_LENGTH = 32;

/**
 * Si la variable est fournie, elle doit être assez longue et pas faite que d'espaces.
 * `src/env.ts` transforme une variable absente en chaîne vide : '' vaut donc « absente »
 * (la prod impose SESSION_SECRET par `:?err` dans compose). Jamais la valeur dans l'erreur.
 */
function requireMinLength(value: string | undefined, name: string, min: number): void {
	if (value === undefined || value === '') return;
	if (value.trim() === '') throw new Error(`${name} ne doit pas être vide`);
	if (value.length < min) throw new Error(`${name} doit faire au moins ${min} caractères`);
}

const DEFAULT_SEUIL_IMPORTANT = 0.4;
const DEFAULT_SEUIL_MAJEUR = 0.7;

/** Seuil d'importance entre 0 et 1 ; '' ou absent donne le défaut. */
function parseSeuil(value: string | undefined, name: string, fallback: number): number {
	const text = value?.trim();
	if (!text) return fallback;
	const n = Number(text);
	if (!Number.isFinite(n) || n < 0 || n > 1)
		throw new Error(`${name} doit être un nombre entre 0 et 1`);
	return n;
}

/** DEV_AUTH_BYPASS : 1 active, 0 ou vide désactive, tout le reste est une erreur. */
function parseBypass(value: string | undefined): boolean {
	const text = value?.trim() ?? '';
	if (text === '' || text === '0') return false;
	if (text === '1') return true;
	throw new Error('DEV_AUTH_BYPASS doit valoir 0 ou 1');
}

const REQUIRED_IN_PRODUCTION = [
	'KEYCLOAK_ISSUER',
	'KEYCLOAK_CLIENT_ID',
	'KEYCLOAK_CLIENT_SECRET',
	'SESSION_SECRET'
] as const;

function checkProduction(raw: RawEnv, bypass: boolean): void {
	if (bypass) throw new Error('DEV_AUTH_BYPASS est interdit avec NODE_ENV=production');
	for (const name of REQUIRED_IN_PRODUCTION) {
		if (!raw[name]?.trim()) throw new Error(`Variable d'environnement manquante : ${name}`);
	}
	if (!/^https:\/\//i.test(raw.KEYCLOAK_ISSUER?.trim() ?? '')) {
		throw new Error('KEYCLOAK_ISSUER doit commencer par https:// en production');
	}
}

/** Hôtes d'une machine de dev : le contournement d'authentification n'a pas d'autre place. */
export const HOTES_LOCAUX: readonly string[] = ['localhost', '127.0.0.1'];

/** Le contournement exige un ORIGIN local quand il est défini (absent = serveur de dev local). */
function checkBypassOrigin(origin: string | undefined): void {
	const text = origin?.trim();
	if (!text) return;
	let host = '';
	try {
		host = new URL(text).hostname;
	} catch {
		// ORIGIN illisible : refusé ci-dessous
	}
	if (!HOTES_LOCAUX.includes(host)) {
		throw new Error('DEV_AUTH_BYPASS exige un ORIGIN en localhost ou 127.0.0.1');
	}
}

/** Valide et normalise les variables ; lève une erreur sans exposer les valeurs. */
export function parseEnv(
	raw: RawEnv,
	nodeEnv: string | undefined = process.env.NODE_ENV
): AppConfig {
	const databaseUrl = raw.DATABASE_URL?.trim();
	if (!databaseUrl) throw new Error("Variable d'environnement manquante : DATABASE_URL");
	if (!/^postgres(ql)?:\/\//.test(databaseUrl)) {
		throw new Error('DATABASE_URL doit commencer par postgres:// ou postgresql://');
	}
	requireMinLength(raw.SESSION_SECRET, 'SESSION_SECRET', MIN_SESSION_SECRET_LENGTH);
	requireMinLength(raw.KEYCLOAK_CLIENT_SECRET, 'KEYCLOAK_CLIENT_SECRET', 1);
	const devAuthBypass = parseBypass(raw.DEV_AUTH_BYPASS);
	const production = nodeEnv === 'production';
	if (production) checkProduction(raw, devAuthBypass);
	else if (devAuthBypass) checkBypassOrigin(raw.ORIGIN);
	const seuilImportant = parseSeuil(
		raw.SEUIL_IMPORTANT,
		'SEUIL_IMPORTANT',
		DEFAULT_SEUIL_IMPORTANT
	);
	const seuilMajeur = parseSeuil(raw.SEUIL_MAJEUR, 'SEUIL_MAJEUR', DEFAULT_SEUIL_MAJEUR);
	if (seuilImportant > seuilMajeur)
		throw new Error('SEUIL_IMPORTANT ne peut dépasser SEUIL_MAJEUR');
	return {
		databaseUrl,
		keycloak: {
			issuer: (raw.KEYCLOAK_ISSUER ?? '').trim().replace(/\/$/, ''),
			clientId: raw.KEYCLOAK_CLIENT_ID ?? '',
			clientSecret: raw.KEYCLOAK_CLIENT_SECRET ?? '',
			sessionSecret: raw.SESSION_SECRET ?? ''
		},
		devAuthBypass,
		production,
		seuilImportant,
		seuilMajeur
	};
}

/** Configuration courante, relue à chaque appel (rien n'est évalué pendant le build). */
export function getConfig(): AppConfig {
	return parseEnv(env);
}
