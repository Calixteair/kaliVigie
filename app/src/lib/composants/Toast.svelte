<script lang="ts">
	// Confirmation d'un tri avec « Annuler » pendant 7 s. La zone live annonce le message.
	import { annulation } from '#lib/client/annuler.svelte';

	let { surAnnuler }: { surAnnuler: (sujet: number) => void } = $props();
	const courant = $derived(annulation.courant);
</script>

<div class="toast" class:visible={courant !== null} role="status" aria-live="polite">
	{#if courant}
		<p>{courant.message}</p>
		{#if courant.sujet !== null}
			{@const sujet = courant.sujet}
			<button type="button" onclick={() => surAnnuler(sujet)}>
				Annuler <span class="sr">(touche u)</span>
			</button>
		{/if}
	{/if}
</div>
