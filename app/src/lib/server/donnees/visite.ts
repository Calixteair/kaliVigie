import type { Sql } from './commun';

/** Un préchargement (survol d'un lien, `Sec-Purpose: prefetch`) n'est pas une visite. */
export function estPrechargement(headers: Headers): boolean {
	return (
		headers.get('sec-purpose')?.includes('prefetch') === true || headers.has('x-sveltekit-preload')
	);
}

/**
 * Nouvelle visite après 30 minutes sans activité : `visite_precedente_le` reprend l'ancienne
 * `derniere_visite_le`. Dans une UPDATE, le membre de droite lit l'ancienne ligne.
 */
export async function marquerVisite(sql: Sql, userId: number): Promise<void> {
	await sql`
		update users set
			visite_precedente_le = case when derniere_visite_le < now() - interval '30 minutes'
				then derniere_visite_le else visite_precedente_le end,
			derniere_visite_le = now()
		where id = ${userId}`;
}
