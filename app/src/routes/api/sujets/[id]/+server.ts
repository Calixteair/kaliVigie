import { json } from '@sveltejs/kit';
import { requireUser } from '#lib/server/auth/guard';
import { getSql } from '#lib/server/db';
import { entierPositif } from '#lib/server/donnees/commun';
import { detailSujet } from '#lib/server/donnees/detail';
import type { RequestHandler } from './$types';

const SANS_CACHE = { 'cache-control': 'no-store' };

export const GET: RequestHandler = async ({ locals, params }) => {
	const user = requireUser(locals);
	const id = entierPositif(params.id);
	if (id === null)
		return json({ erreur: 'Identifiant invalide' }, { status: 400, headers: SANS_CACHE });
	const detail = await detailSujet(getSql(), user.id, id);
	if (!detail) return json({ erreur: 'Introuvable' }, { status: 404, headers: SANS_CACHE });
	return json(detail, { headers: SANS_CACHE });
};
