<script lang="ts">
	import type { Chemin } from '#lib/client/filtres-ui';
	import { resolve } from '$app/paths';
	// Un choix de filtre : un lien vers la même page avec le filtre basculé (marche sans JS).
	import type { Snippet } from 'svelte';

	let { href, actif, children }: { href: Chemin; actif: boolean; children: Snippet } = $props();
</script>

<a
	class="choix"
	href={resolve(href)}
	aria-current={actif ? 'true' : undefined}
	data-sveltekit-noscroll
	data-sveltekit-keepfocus
	data-sveltekit-replacestate
>
	{@render children()}
</a>
