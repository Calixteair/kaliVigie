import { json } from '@sveltejs/kit';
import { filtresDepuisUrl, MAX_Q } from '#lib/filtres';
import { requireUser } from '#lib/server/auth/guard';
import { getSql } from '#lib/server/db';
import { rechercher } from '#lib/server/donnees/recherche';
import type { RequestHandler } from './$types';

const SANS_CACHE = { 'cache-control': 'no-store' };

export const GET: RequestHandler = async ({ locals, url }) => {
	const user = requireUser(locals);
	const q = (url.searchParams.get('q') ?? '').trim().slice(0, MAX_Q);
	const resultats = await rechercher(getSql(), user.id, filtresDepuisUrl(url.searchParams), q);
	return json(resultats, { headers: SANS_CACHE });
};
