// En-têtes de sécurité ajoutés à chaque réponse. La CSP vient de `kit.csp` (nonces, vite.config.ts) ;
// `form-action` y est complété ici : la déconnexion (POST) redirige vers Keycloak, dont l'origine
// n'est connue qu'à l'exécution.

const PERMISSIONS =
	'camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()';

/** Ajoute l'origine de Keycloak à `form-action` d'une CSP, ou renvoie la CSP telle quelle. */
export function cspAvecKeycloak(csp: string, origine: string | null): string {
	if (!origine) return csp;
	return csp.replace(/(^|;\s*)form-action ([^;]*)/, `$1form-action $2 ${origine}`);
}

/** Origine d'une URL d'émetteur, ou null si elle est vide ou invalide (développement sans Keycloak). */
export function origineDe(url: string): string | null {
	try {
		return new URL(url).origin;
	} catch {
		return null;
	}
}

/** Pose les en-têtes ; une réponse servie avec une session n'est jamais mise en cache. */
export function appliquerEntetes(response: Response, session: boolean, issuer: string): Response {
	const h = response.headers;
	h.set('X-Content-Type-Options', 'nosniff');
	h.set('Referrer-Policy', 'same-origin');
	h.set('X-Frame-Options', 'DENY');
	h.set('Permissions-Policy', PERMISSIONS);
	if (session) h.set('Cache-Control', 'private, no-store');
	const csp = h.get('content-security-policy');
	if (csp) h.set('content-security-policy', cspAvecKeycloak(csp, origineDe(issuer)));
	return response;
}
