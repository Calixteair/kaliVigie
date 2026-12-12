import { redirect } from '@sveltejs/kit';
import { getDiscovery, logoutUrl } from '#lib/server/auth/oidc';
import { destroySession } from '#lib/server/auth/session';
import { destroyIdToken, readIdToken } from '#lib/server/auth/transitoire';
import { revoquerSessions } from '#lib/server/auth/users';
import { getSql } from '#lib/server/db';
import { getConfig, type KeycloakConfig } from '#lib/server/env';
import type { RequestHandler } from './$types';

/** URL de déconnexion Keycloak, ou null si l'émetteur n'en propose pas ou ne répond pas. */
async function keycloakLogout(
	keycloak: KeycloakConfig,
	returnTo: string,
	idTokenHint: string | null
): Promise<string | null> {
	try {
		return logoutUrl(await getDiscovery(keycloak.issuer), keycloak, returnTo, idTokenHint);
	} catch {
		return null;
	}
}

/**
 * Déconnexion en POST seulement (un GET pourrait être déclenché depuis un autre site). Elle
 * incrémente la génération de session : tous les cookies de cet utilisateur deviennent invalides.
 */
export const POST: RequestHandler = async ({ url, cookies, locals }) => {
	const { keycloak, devAuthBypass, production } = getConfig();
	const hint = readIdToken(cookies, keycloak.sessionSecret, production);
	destroySession(cookies, production);
	destroyIdToken(cookies, production);
	if (locals.user && !devAuthBypass) await revoquerSessions(getSql(), locals.user.id);
	const target = devAuthBypass ? null : await keycloakLogout(keycloak, `${url.origin}/`, hint);
	if (!target) redirect(303, '/');
	redirect(303, target, { external: [new URL(target).origin] });
};
