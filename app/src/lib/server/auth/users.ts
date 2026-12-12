import type { Sql } from '../db';
import type { OidcProfile } from './oidc';
import type { SessionIdentity, SessionUser } from './session';

export const DEV_SUB = 'dev-local';
/** Rôles client Keycloak : `utilisateur` ouvre l'accès, `admin` permet de modifier l'inventaire. */
export const ROLE_UTILISATEUR = 'utilisateur';
export const ROLE_ADMIN = 'admin';

const DEV_PROFILE: OidcProfile = {
	sub: DEV_SUB,
	email: '',
	name: 'dev',
	roles: [ROLE_UTILISATEUR, ROLE_ADMIN]
};
const CACHE_TTL_MS = 60_000;
const cache = new Map<number, { at: number; etat: UserEtat | null }>();

interface UserRow {
	id: number;
	oidc_sub: string;
	nom_affiche: string | null;
	est_admin: boolean;
	session_epoch: number;
}

/** Utilisateur et génération de sa session, tels qu'ils sont en base. */
export interface UserEtat {
	user: SessionUser;
	epoch: number;
}

const toEtat = (row: UserRow): UserEtat => ({
	user: { id: row.id, oidcSub: row.oidc_sub, nom: row.nom_affiche ?? '', admin: row.est_admin },
	epoch: row.session_epoch
});

export const identiteDe = ({ user, epoch }: UserEtat): SessionIdentity => ({
	id: user.id,
	oidcSub: user.oidcSub,
	epoch
});

/** Crée l'utilisateur à la première connexion, sinon rafraîchit adresse, nom et rôle depuis les claims. */
export async function upsertUser(sql: Sql, profile: OidcProfile): Promise<UserEtat> {
	const email = profile.email || null;
	const nom = profile.name || null;
	const admin = profile.roles.includes(ROLE_ADMIN);
	const [row] = await sql<UserRow[]>`
		insert into users (oidc_sub, email, nom_affiche, est_admin)
		values (${profile.sub}, ${email}, ${nom}, ${admin})
		on conflict (oidc_sub) do update
			set email = coalesce(excluded.email, users.email),
			    nom_affiche = coalesce(excluded.nom_affiche, users.nom_affiche),
			    est_admin = excluded.est_admin
		returning id::int as id, oidc_sub, nom_affiche, est_admin, session_epoch`;
	cache.delete(row.id);
	return toEtat(row);
}

/** Utilisateur local du contournement de dev (créé s'il est absent), administrateur. */
export async function getDevUser(sql: Sql): Promise<SessionUser> {
	return (await upsertUser(sql, DEV_PROFILE)).user;
}

/** Compte qui n'a plus le rôle `utilisateur` : droits retirés et sessions en cours révoquées. */
export async function revoquerParSub(sql: Sql, oidcSub: string): Promise<void> {
	const rows = await sql<{ id: number }[]>`
		update users set est_admin = false, session_epoch = session_epoch + 1
		where oidc_sub = ${oidcSub} returning id::int as id`;
	for (const { id } of rows) cache.delete(id);
}

/** Déconnexion : l'incrément invalide les cookies de toutes les sessions de l'utilisateur. */
export async function revoquerSessions(sql: Sql, userId: number): Promise<void> {
	await sql`update users set session_epoch = session_epoch + 1 where id = ${userId}`;
	cache.delete(userId);
}

/** Vide le cache des lectures (tests). */
export const resetUserCache = (): void => cache.clear();

/**
 * Utilisateur du cookie si la session est toujours valide : même génération qu'en base. Lecture en
 * base mise en cache 60 s (la révocation locale vide le cache, un autre processus attend l'échéance).
 */
export async function chargerSession(
	sql: Sql,
	identity: SessionIdentity
): Promise<SessionUser | null> {
	let hit = cache.get(identity.id);
	if (!hit || Date.now() - hit.at >= CACHE_TTL_MS) {
		const [row] = await sql<UserRow[]>`
			select id::int as id, oidc_sub, nom_affiche, est_admin, session_epoch
			from users where id = ${identity.id}`;
		hit = { at: Date.now(), etat: row ? toEtat(row) : null };
		cache.set(identity.id, hit);
	}
	const { etat } = hit;
	if (!etat || etat.epoch !== identity.epoch || etat.user.oidcSub !== identity.oidcSub) return null;
	return etat.user;
}
