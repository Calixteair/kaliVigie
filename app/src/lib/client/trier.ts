// Envoi d'une décision de tri (ou de son annulation) aux actions du flux, sans rechargement de page.
import { deserialize } from '$app/forms';
import { goto, invalidateAll } from '$app/navigation';
import type { ActionTri } from '#lib/types';
import { lienAction } from './filtres-ui';

export type ResultatEnvoi = { ok: true } | { ok: false; message: string };

const MESSAGE_ECHEC = "L'action a échoué. Réessaie dans un instant.";
const MESSAGE_SESSION = 'Ta session a expiré. Reconnecte-toi, tes tris ne sont pas enregistrés.';
const MESSAGE_REFUS = "Tu n'as pas le droit de faire cela.";

/** Redirection (session expirée) : on suit l'adresse si elle est interne, sans jamais annoncer un succès. */
async function suivreRedirection(location: string): Promise<ResultatEnvoi> {
	if (location.startsWith('/') && !location.startsWith('//')) {
		// Adresse venue du serveur, relative à l'application : navigation complète si ce n'est pas une page.
		// eslint-disable-next-line svelte/no-navigation-without-resolve
		await goto(location, { invalidateAll: true });
	}
	return { ok: false, message: MESSAGE_SESSION };
}

/** Lit la réponse d'une action : seul `success` compte comme enregistré. */
export async function interpreter(reponse: Response): Promise<ResultatEnvoi> {
	if (reponse.status === 403) return { ok: false, message: MESSAGE_REFUS };
	if (reponse.redirected) return suivreRedirection(new URL(reponse.url).pathname);
	const resultat = deserialize(await reponse.text());
	if (resultat.type === 'redirect') return suivreRedirection(resultat.location);
	if (resultat.type !== 'success' || !reponse.ok) return { ok: false, message: MESSAGE_ECHEC };
	await invalidateAll();
	return { ok: true };
}

async function envoyer(
	action: 'trier' | 'annuler',
	corps: Record<string, string>
): Promise<ResultatEnvoi> {
	const donnees = new FormData();
	for (const [cle, valeur] of Object.entries(corps)) donnees.set(cle, valeur);
	try {
		return await interpreter(
			await fetch(lienAction(location.search, action), {
				method: 'POST',
				body: donnees,
				headers: { accept: 'application/json', 'x-sveltekit-action': 'true' }
			})
		);
	} catch {
		return { ok: false, message: 'Connexion impossible. Tes tris sont gardés, réessaie.' };
	}
}

export const trierSujet = (sujet: number, action: ActionTri) =>
	envoyer('trier', { sujet: String(sujet), action });

export const annulerSujet = (sujet: number) => envoyer('annuler', { sujet: String(sujet) });
