// Décisions de tri : lu, plus tard, pas intéressé (archive + vote -1). Une seule décision par sujet.
import type { ActionTri } from '#lib/types';
import type { Sql } from './commun';

type Tx = Parameters<Parameters<Sql['begin']>[1]>[0];

/** Retire les décisions de l'utilisateur sur le sujet, et le vote négatif d'un ancien « pas intéressé ». */
async function retirerDecision(tx: Tx, userId: number, sujetId: number): Promise<boolean> {
	const retirees = await tx<{ type: string }[]>`
		delete from feedback where user_id = ${userId} and sujet_id = ${sujetId} returning type::text`;
	if (retirees.some((r) => r.type === 'archive')) {
		await tx`delete from votes where user_id = ${userId} and sujet_id = ${sujetId} and valeur = -1`;
	}
	return retirees.length > 0;
}

const TYPE_FEEDBACK: Record<ActionTri, 'lu' | 'plus_tard' | 'archive'> = {
	lu: 'lu',
	plus_tard: 'plus_tard',
	pas_interesse: 'archive'
};

/** Vrai si le sujet existe ; la nouvelle décision remplace l'ancienne. */
export async function trier(
	sql: Sql,
	userId: number,
	sujetId: number,
	action: ActionTri
): Promise<boolean> {
	return sql.begin(async (tx) => {
		await retirerDecision(tx, userId, sujetId);
		const ajout = await tx`
			insert into feedback (user_id, sujet_id, type)
			select ${userId}, id, ${TYPE_FEEDBACK[action]}::type_feedback from sujets where id = ${sujetId}`;
		if (ajout.count === 0) return false;
		if (action === 'pas_interesse') {
			await tx`
				insert into votes (user_id, sujet_id, valeur) values (${userId}, ${sujetId}, -1)
				on conflict (user_id, sujet_id) do update set valeur = -1, cree_le = now()`;
		}
		return true;
	});
}

/** Annule la décision en cours ; vrai s'il y en avait une. */
export async function annuler(sql: Sql, userId: number, sujetId: number): Promise<boolean> {
	return sql.begin((tx) => retirerDecision(tx, userId, sujetId));
}
