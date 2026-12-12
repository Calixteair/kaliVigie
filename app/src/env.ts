import { defineEnvVars } from '@sveltejs/kit/env';

const optional = (value: string | undefined): string => value ?? '';

// Variables privées lues au démarrage. DATABASE_URL est toujours obligatoire ; Keycloak et
// SESSION_SECRET le deviennent en production (validé par lib/server/env.ts, pas ici : '' = absente).
export const variables = defineEnvVars({
	DATABASE_URL: { description: 'URL Postgres' },
	KEYCLOAK_ISSUER: { schema: optional },
	KEYCLOAK_CLIENT_ID: { schema: optional },
	KEYCLOAK_CLIENT_SECRET: { schema: optional },
	SESSION_SECRET: { schema: optional },
	SEUIL_IMPORTANT: { schema: optional },
	SEUIL_MAJEUR: { schema: optional },
	DEV_AUTH_BYPASS: { schema: optional },
	ORIGIN: { schema: optional }
});
