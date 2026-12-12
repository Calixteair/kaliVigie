import { error, redirect } from '@sveltejs/kit';
import { safeRetour } from '#lib/server/auth/guard';
import { buildLoginRequest, getDiscovery } from '#lib/server/auth/oidc';
import { saveFlow } from '#lib/server/auth/transitoire';
import { getConfig } from '#lib/server/env';
import type { RequestHandler } from './$types';

export const GET: RequestHandler = async ({ url, cookies }) => {
	const { keycloak, devAuthBypass, production } = getConfig();
	if (devAuthBypass) redirect(303, '/');
	let target: string;
	try {
		const request = buildLoginRequest(
			await getDiscovery(keycloak.issuer),
			keycloak,
			`${url.origin}/auth/callback`
		);
		const retour = safeRetour(url.searchParams.get('retour'));
		saveFlow(cookies, { ...request, retour }, keycloak.sessionSecret, production);
		target = request.url;
	} catch (err) {
		console.error('[auth] connexion impossible', err instanceof Error ? err.message : err);
		error(503, 'Connexion indisponible');
	}
	redirect(303, target, { external: [new URL(target).origin] });
};
