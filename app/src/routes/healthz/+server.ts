import { json } from '@sveltejs/kit';
import { isDbUp } from '#lib/server/db';
import type { RequestHandler } from './$types';

const NO_STORE = { 'cache-control': 'no-store' };

export const GET: RequestHandler = async () => {
	if (await isDbUp()) return json({ status: 'ok', db: true }, { headers: NO_STORE });
	return json({ status: 'error', db: false }, { status: 503, headers: NO_STORE });
};
