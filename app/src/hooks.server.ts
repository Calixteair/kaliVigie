import { error, json } from '@sveltejs/kit';
import type { Handle, ServerInit } from '@sveltejs/kit/hooks';
import { appliquerEntetes } from '#lib/server/auth/entetes';
import { decide } from '#lib/server/auth/guard';
import { readSession, renewSession, type SessionUser } from '#lib/server/auth/session';
import { chargerSession, getDevUser } from '#lib/server/auth/users';
import { getSql } from '#lib/server/db';
import { getConfig, HOTES_LOCAUX, type AppConfig } from '#lib/server/env';
import type { RequestEvent } from '@sveltejs/kit';

let devUser: Promise<SessionUser> | undefined;

/** Utilisateur local du contournement de dev, créé une fois par process. */
function localDevUser(): Promise<SessionUser> {
	devUser ??= getDevUser(getSql()).catch((err: unknown) => {
		devUser = undefined;
		throw err;
	});
	return devUser;
}

/** Refuse de démarrer sur une configuration invalide (DEV_AUTH_BYPASS en production, Keycloak manquant). */
export const init: ServerInit = () => {
	getConfig();
};

/**
 * Utilisateur de la requête. Le cookie prouve l'identité et la génération de session ; le nom, le
 * rôle admin et la révocation viennent de la base (lecture mise en cache 60 s).
 */
async function utilisateur(event: RequestEvent, config: AppConfig): Promise<SessionUser | null> {
	if (config.devAuthBypass) {
		if (!HOTES_LOCAUX.includes(event.url.hostname)) error(403, 'Contournement de dev refusé');
		return localDevUser();
	}
	const { sessionSecret } = config.keycloak;
	const claims = readSession(event.cookies, sessionSecret, config.production);
	const user = claims ? await chargerSession(getSql(), claims) : null;
	if (claims && user) renewSession(event.cookies, claims, sessionSecret, config.production);
	return user;
}

export const handle: Handle = async ({ event, resolve }) => {
	const config = getConfig();
	event.locals.user = await utilisateur(event, config);
	const verdict = decide(event.url, event.locals.user !== null);
	const reponse =
		verdict.kind === 'unauthorized'
			? json({ message: 'Non connecté' }, { status: 401 })
			: verdict.kind === 'redirect'
				? new Response(null, { status: 303, headers: { location: verdict.to } })
				: await resolve(event);
	return appliquerEntetes(reponse, event.locals.user !== null, config.keycloak.issuer);
};
