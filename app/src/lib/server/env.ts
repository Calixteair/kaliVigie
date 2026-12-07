import * as env from '$app/env/private';

/** Variables Keycloak et session : lues mais inutilisées avant P6. */
export interface KeycloakConfig {
	issuer: string;
	clientId: string;
	clientSecret: string;
	sessionSecret: string;
}

export interface AppConfig {
	databaseUrl: string;
	keycloak: KeycloakConfig;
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

/** Valide et normalise les variables ; lève une erreur sans exposer les valeurs. */
export function parseEnv(raw: RawEnv): AppConfig {
	const databaseUrl = raw.DATABASE_URL?.trim();
	if (!databaseUrl) throw new Error("Variable d'environnement manquante : DATABASE_URL");
	if (!/^postgres(ql)?:\/\//.test(databaseUrl)) {
		throw new Error('DATABASE_URL doit commencer par postgres:// ou postgresql://');
	}
	requireMinLength(raw.SESSION_SECRET, 'SESSION_SECRET', MIN_SESSION_SECRET_LENGTH);
	requireMinLength(raw.KEYCLOAK_CLIENT_SECRET, 'KEYCLOAK_CLIENT_SECRET', 1);
	return {
		databaseUrl,
		keycloak: {
			issuer: (raw.KEYCLOAK_ISSUER ?? '').trim().replace(/\/$/, ''),
			clientId: raw.KEYCLOAK_CLIENT_ID ?? '',
			clientSecret: raw.KEYCLOAK_CLIENT_SECRET ?? '',
			sessionSecret: raw.SESSION_SECRET ?? ''
		}
	};
}

/** Configuration courante, relue à chaque appel (rien n'est évalué pendant le build). */
export function getConfig(): AppConfig {
	return parseEnv(env);
}
