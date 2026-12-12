import { error, redirect } from '@sveltejs/kit';
import { exchangeCode, type Identity } from '#lib/server/auth/oidc';
import { createSession } from '#lib/server/auth/session';
import { saveIdToken, takeFlow, type FlowState } from '#lib/server/auth/transitoire';
import { identiteDe, revoquerParSub, ROLE_UTILISATEUR, upsertUser } from '#lib/server/auth/users';
import { getSql } from '#lib/server/db';
import { getConfig } from '#lib/server/env';
import type { RequestHandler } from './$types';

const MESSAGE_SANS_ROLE =
	"Accès refusé : ton compte n'a pas le rôle « utilisateur » sur kaliVigie. Demande-le à l'administrateur.";

/** Échange le code et vérifie le jeton d'identité ; toute erreur devient un 403 sans détail. */
async function identifier(code: string, flow: FlowState, origin: string): Promise<Identity> {
	try {
		return await exchangeCode(code, flow, getConfig().keycloak, `${origin}/auth/callback`);
	} catch (err) {
		console.error('[auth] échec du retour OIDC', err instanceof Error ? err.message : err);
		error(403, 'Connexion refusée');
	}
}

/** Sans le rôle `utilisateur`, rien n'est créé ; un compte connu perd ses droits et ses sessions. */
async function refuserSansRole(identity: Identity): Promise<void> {
	if (identity.profile.roles.includes(ROLE_UTILISATEUR)) return;
	await revoquerParSub(getSql(), identity.profile.sub);
	error(403, MESSAGE_SANS_ROLE);
}

export const GET: RequestHandler = async ({ url, cookies }) => {
	const { keycloak, production } = getConfig();
	const state = url.searchParams.get('state');
	const flow = takeFlow(cookies, state, keycloak.sessionSecret, production);
	const code = url.searchParams.get('code');
	if (!flow || !code) error(400, 'Connexion invalide ou expirée');
	const identity = await identifier(code, flow, url.origin);
	await refuserSansRole(identity);
	const etat = await upsertUser(getSql(), identity.profile);
	createSession(cookies, identiteDe(etat), keycloak.sessionSecret, production);
	saveIdToken(cookies, identity.idToken, keycloak.sessionSecret, production);
	redirect(303, flow.retour);
};
