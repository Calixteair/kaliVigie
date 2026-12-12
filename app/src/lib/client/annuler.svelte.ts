// Message de confirmation d'un tri, avec « Annuler » pendant 7 secondes. Annoncé aux lecteurs d'écran.

export const DELAI_ANNULER_MS = 7000;

export interface Annulation {
	message: string;
	/** Sujet dont la décision peut être annulée ; null pour un simple message. */
	sujet: number | null;
}

class MessageAnnulable {
	courant = $state<Annulation | null>(null);
	#minuteur: ReturnType<typeof setTimeout> | undefined;

	afficher(message: string, sujet: number | null): void {
		clearTimeout(this.#minuteur);
		this.courant = { message, sujet };
		this.#minuteur = setTimeout(() => this.effacer(), DELAI_ANNULER_MS);
	}

	effacer(): void {
		clearTimeout(this.#minuteur);
		this.courant = null;
	}
}

export const annulation = new MessageAnnulable();

export const MESSAGES_TRI = {
	lu: 'Marqué comme lu.',
	plus_tard: 'Mis de côté pour plus tard.',
	retour: 'Remis dans les sujets à trier.',
	pas_interesse: 'Masqué. Ce type de sujet remontera moins.'
} as const;
