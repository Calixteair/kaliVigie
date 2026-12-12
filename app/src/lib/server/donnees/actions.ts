// Enveloppe commune des actions de formulaire : erreurs de validation en 400, accès refusé en 403,
// le reste en 500 sans détail. Hors `use:enhance` (formulaire sans JS), une action réussie
// redirige en 303 vers la page d'origine pour que l'actualiser ne rejoue pas le POST.
import { fail, redirect } from '@sveltejs/kit';
import { ErreurInterdit, safeRetour } from '../auth/guard';
import { ErreurValidation, resumeErreur } from './commun';

export interface Echec {
	erreur: string;
}

type Resultat = { ok: true } & Record<string, unknown>;

/** Ce que l'action reçoit de SvelteKit (`request` et `url` de l'évènement). */
export interface Contexte {
	request: Request;
	url: URL;
}

/** En-tête que `use:enhance` ajoute à son appel : l'interface gère alors elle-même le résultat. */
const ENTETE_ENHANCE = 'x-sveltekit-action';

/** Page d'origine du formulaire (Referer du même site, sinon l'URL de l'action), sans clés `/…`. */
export function retourApresAction({ request, url }: Contexte): string {
	const referer = request.headers.get('referer');
	try {
		const origine = referer ? new URL(referer) : null;
		if (origine && origine.origin === url.origin)
			return safeRetour(origine.pathname + origine.search);
	} catch {
		// Referer illisible : on retombe sur l'URL de l'action
	}
	return safeRetour(url.pathname + url.search);
}

/** Paramètre de retour qui fait proposer « Annuler » après un tri sans JS (chiffres seulement). */
export const PARAM_ANNULABLE = 'annulable';

/** Retour de l'action : sans `annulable` d'un tri précédent, avec l'identifiant du sujet venant d'être trié. */
function retourFinal(contexte: Contexte, resultat: Resultat): string {
	const retour = new URL(retourApresAction(contexte), 'http://app.invalid');
	retour.searchParams.delete(PARAM_ANNULABLE);
	const trie = contexte.url.searchParams.has('/trier') ? resultat.sujet : null;
	if (typeof trie === 'number' && Number.isSafeInteger(trie) && trie > 0) {
		retour.searchParams.set(PARAM_ANNULABLE, String(trie));
	}
	return safeRetour(retour.pathname + retour.search);
}

function enEchec(err: unknown) {
	if (err instanceof ErreurValidation) return fail(400, { erreur: err.message } satisfies Echec);
	if (err instanceof ErreurInterdit) return fail(403, { erreur: err.message } satisfies Echec);
	console.error('[action] échec inattendu', resumeErreur(err));
	return fail(500, { erreur: 'Erreur interne.' } satisfies Echec);
}

export async function executer(contexte: Contexte, travail: () => Promise<Resultat | null>) {
	let resultat: Resultat | null;
	try {
		resultat = await travail();
	} catch (err) {
		return enEchec(err);
	}
	if (!resultat) return fail(404, { erreur: 'Introuvable.' } satisfies Echec);
	if (!contexte.request.headers.has(ENTETE_ENHANCE)) redirect(303, retourFinal(contexte, resultat));
	return resultat;
}
