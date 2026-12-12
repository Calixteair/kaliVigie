<script lang="ts">
	// Coque en trois zones : barre latérale (1280 px et plus), liste, détail (1024 px et plus).
	import type { Snippet } from 'svelte';

	interface Props {
		lateral?: Snippet;
		liste: Snippet;
		detail?: Snippet;
		panneauOuvert?: boolean;
		sansDetail?: boolean;
	}
	let { lateral, liste, detail, panneauOuvert = false, sansDetail = false }: Props = $props();
</script>

<div class="coque" class:sans-detail={!detail || sansDetail} class:sans-lateral={!lateral}>
	{#if lateral}{@render lateral()}{/if}
	<main id="contenu" class="zone-liste" class:panneau-ouvert={panneauOuvert} tabindex="-1">
		{@render liste()}
	</main>
	{#if detail}{@render detail()}{/if}
</div>
