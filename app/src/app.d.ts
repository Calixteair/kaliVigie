import type { SessionUser } from '$lib/server/auth/session';

declare global {
	namespace App {
		interface Locals {
			/**
			 * Renseigné par hooks.server.ts ; null sans session (routes publiques seulement).
			 * `admin` : rôle client Keycloak « admin » (inventaire global modifiable).
			 */
			user: SessionUser | null;
		}
	}
}

export {};
