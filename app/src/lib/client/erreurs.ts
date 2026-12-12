// Message d'erreur d'une form action (`fail(400, { message })`), quelle que soit sa forme exacte.
export function messageErreur(form: unknown): string | null {
	if (typeof form !== 'object' || form === null) return null;
	const f = form as Record<string, unknown>;
	for (const cle of ['message', 'erreur', 'error']) if (typeof f[cle] === 'string') return f[cle];
	return null;
}
