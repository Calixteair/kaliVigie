import { defineEnvVars } from '@sveltejs/kit/env';

const optional = (value: string | undefined): string => value ?? '';

// Variables privées lues au démarrage. DATABASE_URL est la seule obligatoire en P0 ;
// les variables Keycloak servent à partir de P6.
export const variables = defineEnvVars({
	DATABASE_URL: { description: 'URL Postgres' },
	KEYCLOAK_ISSUER: { schema: optional },
	KEYCLOAK_CLIENT_ID: { schema: optional },
	KEYCLOAK_CLIENT_SECRET: { schema: optional },
	SESSION_SECRET: { schema: optional }
});
