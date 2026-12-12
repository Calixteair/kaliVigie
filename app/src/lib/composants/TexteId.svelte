<script lang="ts">
	// Texte avec les identifiants (CVE, numéros de texte) en police mono, sans HTML brut.
	import { segments } from '#lib/client/format';

	let { texte }: { texte: string } = $props();
</script>

{#each segments(texte) as s, i (i)}{#if s.identifiant}<code class="id">
			{s.texte}
		</code>{:else}{s.texte}{/if}{/each}
