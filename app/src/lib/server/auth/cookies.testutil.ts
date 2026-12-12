import type { Cookies } from '@sveltejs/kit';

/** Faux `Cookies` de SvelteKit : mémorise valeurs et options posées. */
export function fakeCookies(initial: Record<string, string> = {}) {
	const jar = new Map(Object.entries(initial));
	const options = new Map<string, Record<string, unknown>>();
	const cookies = {
		get: (name: string) => jar.get(name),
		set: (name: string, value: string, opts: Record<string, unknown>) => {
			jar.set(name, value);
			options.set(name, opts);
		},
		delete: (name: string) => void jar.delete(name),
		getAll: () => [...jar].map(([name, value]) => ({ name, value }))
	} as unknown as Cookies;
	return { cookies, jar, options };
}
