// Utilisateur connecté, tel que `+layout.server.ts` l'expose dans `data.user`. Lecture défensive.
export interface Utilisateur {
	nom: string;
	admin: boolean;
}

export function utilisateurDe(data: unknown): Utilisateur {
	const brut = typeof data === 'object' && data !== null ? (data as { user?: unknown }).user : null;
	const u = typeof brut === 'object' && brut !== null ? (brut as Record<string, unknown>) : {};
	return { nom: typeof u.nom === 'string' ? u.nom : '', admin: u.admin === true };
}
