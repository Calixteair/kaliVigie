<script lang="ts">
	// Pastille de fiabilité : forme + libellé + couleur. La couleur n'est jamais seule à porter le sens.
	import { cleFiabilite, FIABILITE } from '#lib/client/libelles';
	import type { Fiabilite } from '#lib/types';

	let { valeur }: { valeur: Fiabilite | 'non_evaluee' | null } = $props();
	const f = $derived(FIABILITE[valeur === null ? cleFiabilite(null) : valeur]);
</script>

<span class="fiab fiab-{f.classe}">
	<svg viewBox="0 0 16 16" aria-hidden="true">
		{#if f.forme === 'ok'}
			<circle class="fiab-forme" cx="8" cy="8" r="7" />
			<path class="fiab-glyphe" d="M4.8 8.2l2.3 2.3 4.2-4.6" />
		{:else if f.forme === 'warn'}
			<path class="fiab-forme" d="M8 .8l7.2 7.2L8 15.2.8 8z" />
			<path class="fiab-glyphe" d="M5.4 8h5.2" />
		{:else if f.forme === 'bad'}
			<path
				class="fiab-forme"
				d="M8 1.2l7.4 13H.6z"
				stroke-linejoin="round"
				stroke="currentColor"
				stroke-width="1"
			/>
			<path class="fiab-glyphe" d="M8 6v4M8 12v.01" />
		{:else}
			<circle class="nd-forme" cx="8" cy="8" r="6.8" />
			<path
				class="nd-glyphe"
				d="M6.2 6.4c.2-1.2 1-1.7 1.9-1.7 1 0 1.8.6 1.8 1.6 0 1.5-1.9 1.4-1.9 3M8 11.6v.01"
			/>
		{/if}
	</svg>{f.libelle}
</span>
