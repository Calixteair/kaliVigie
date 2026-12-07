import { isDbUp } from '#lib/server/db';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async () => ({ db: await isDbUp() });
