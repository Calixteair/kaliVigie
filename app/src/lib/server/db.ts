import postgres from 'postgres';
import { getConfig } from './env';

export type Sql = ReturnType<typeof postgres>;

const DB_CHECK_TIMEOUT_MS = 2000;
const SHUTDOWN_TIMEOUT_S = 5;
const SHUTDOWN_SIGNALS = ['SIGTERM', 'SIGINT'] as const;

let instance: Sql | undefined;
let shutdownInstalled = false;

/** Ferme le pool à l'arrêt ; ne quitte le process que si personne d'autre n'écoute le signal. */
function installShutdownHandlers(sql: Sql): void {
	if (shutdownInstalled) return;
	shutdownInstalled = true;
	for (const signal of SHUTDOWN_SIGNALS) {
		process.once(signal, () => {
			sql
				.end({ timeout: SHUTDOWN_TIMEOUT_S })
				.catch(() => console.error('[db] fermeture du pool en échec'))
				.finally(() => {
					if (process.listenerCount(signal) === 0) process.exit(0);
				});
		});
	}
}

/** Client paresseux : aucune connexion n'est ouverte avant la première requête. SQL brut uniquement. */
export function getSql(): Sql {
	if (!instance) {
		instance = postgres(getConfig().databaseUrl, {
			max: 5,
			connect_timeout: 5,
			idle_timeout: 20
		});
		installShutdownHandlers(instance);
	}
	return instance;
}

function rejectAfter(ms: number): { promise: Promise<never>; cancel: () => void } {
	let timer: NodeJS.Timeout | undefined;
	const promise = new Promise<never>((_, reject) => {
		timer = setTimeout(() => reject(new Error('délai dépassé')), ms);
	});
	return { promise, cancel: () => clearTimeout(timer) };
}

/** Vrai si la base répond à `select 1` en moins de 2 s. Ne propage jamais d'erreur. */
export async function isDbUp(): Promise<boolean> {
	let sql: Sql;
	try {
		sql = getSql();
	} catch {
		console.error('[db] configuration invalide : DATABASE_URL absente ou mal formée');
		return false;
	}
	const timeout = rejectAfter(DB_CHECK_TIMEOUT_MS);
	try {
		await Promise.race([sql`select 1`, timeout.promise]);
		return true;
	} catch (err) {
		const reason =
			err instanceof Error && err.message === 'délai dépassé' ? 'délai dépassé' : 'erreur';
		console.error(`[db] base injoignable (${reason})`);
		return false;
	} finally {
		timeout.cancel();
	}
}
