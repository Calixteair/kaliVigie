import adapter from '@sveltejs/adapter-node';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [
		sveltekit({
			compilerOptions: {
				// Force runes mode for the project, except for libraries. Can be removed in svelte 6.
				runes: ({ filename }) =>
					filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},

			adapter: adapter(),

			// CSP avec nonces pour les scripts en ligne de SvelteKit. Svelte 5 pose ses styles dans des
			// fichiers .css : seuls les attributs `style=""` rendus côté serveur (style-src-attr) ont besoin
			// de 'unsafe-inline'. `form-action` reçoit l'origine de Keycloak à l'exécution
			// (lib/server/auth/entetes.ts) : la déconnexion (POST) y redirige.
			csp: {
				mode: 'auto',
				directives: {
					'default-src': ['self'],
					'script-src': ['self'],
					'style-src': ['self'],
					'style-src-attr': ['unsafe-inline'],
					'img-src': ['self', 'data:'],
					'font-src': ['self'],
					'connect-src': ['self'],
					'object-src': ['none'],
					'base-uri': ['self'],
					'frame-ancestors': ['none'],
					'form-action': ['self']
				}
			}
		})
	]
});
