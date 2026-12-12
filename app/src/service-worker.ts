/// <reference types="@sveltejs/kit" />
/// <reference no-default-lib="true"/>
/// <reference lib="esnext" />
/// <reference lib="webworker" />
// Cache de la coquille seulement : scripts, styles, polices et icônes versionnés.
// Jamais de réponse /api/*, ni de page authentifiée, en cache persistant : tout le reste passe au réseau.
import { assets, immutable } from '$app/manifest';
import { self as sw } from '$app/service-worker';

const CACHE = 'kalivigie-coquille';
const COQUILLE = new Set<string>([
	...immutable.map((f) => f.path),
	...assets.map((f) => f.path).filter((p) => p.startsWith('/fonts/') || p.startsWith('/icons/'))
]);

sw.addEventListener('install', (event) => {
	event.waitUntil(
		caches
			.open(CACHE)
			.then((cache) => cache.addAll([...COQUILLE]))
			.then(() => sw.skipWaiting())
	);
});

sw.addEventListener('activate', (event) => {
	event.waitUntil(purger().then(() => sw.clients.claim()));
});

/** Retire du cache les fichiers d'une version précédente. */
async function purger(): Promise<void> {
	const cache = await caches.open(CACHE);
	for (const requete of await cache.keys())
		if (!COQUILLE.has(new URL(requete.url).pathname)) await cache.delete(requete);
}

sw.addEventListener('fetch', (event) => {
	const { request } = event;
	if (request.method !== 'GET') return;
	const url = new URL(request.url);
	if (url.origin !== sw.location.origin || !COQUILLE.has(url.pathname)) return;
	event.respondWith(
		caches.open(CACHE).then(async (cache) => (await cache.match(request)) ?? fetch(request))
	);
});
