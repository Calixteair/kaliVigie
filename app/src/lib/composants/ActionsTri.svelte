<script lang="ts">
	// Les trois décisions de tri. Un formulaire POST qui marche sans JS ; avec JS, envoi sans rechargement.
	import { enhance } from '$app/forms';
	import { lienAction } from '#lib/client/filtres-ui';
	import type { ActionTri } from '#lib/types';
	import Icone from './Icone.svelte';

	interface Props {
		sujet: number;
		/** Adresse (`location.search`) de la page, pour ne pas perdre les filtres. */
		recherche: string;
		/** Dans « Plus tard », la même touche remet le sujet à trier. */
		dansPlusTard: boolean;
		variante: 'ligne' | 'detail';
		surDecision: (sujet: number, action: ActionTri) => void;
	}
	let { sujet, recherche, dansPlusTard, variante, surDecision }: Props = $props();

	const libellePlus = $derived(dansPlusTard ? 'Remettre à trier' : 'Plus tard');

	function interceptee({ formData, cancel }: { formData: FormData; cancel: () => void }) {
		cancel();
		surDecision(sujet, formData.get('action') as ActionTri);
	}
</script>

<form
	method="POST"
	action={lienAction(recherche, 'trier')}
	use:enhance={interceptee}
	class={variante === 'ligne' ? 'actions-ligne' : 'detail-pied'}
>
	<input type="hidden" name="sujet" value={sujet} />
	{#if variante === 'ligne'}
		<button class="bouton-icone" name="action" value="lu" aria-label="Lu" title="Lu (l)">
			<Icone nom="check" />
		</button>
		<button
			class="bouton-icone"
			name="action"
			value="plus_tard"
			aria-label={libellePlus}
			title="{libellePlus} (p)"
		>
			<Icone nom="horloge" />
		</button>
		<button
			class="bouton-icone"
			name="action"
			value="pas_interesse"
			aria-label="Pas intéressé"
			title="Pas intéressé (x)"
		>
			<Icone nom="masquer" />
		</button>
	{:else}
		<button class="bouton principal" name="action" value="lu">
			<Icone nom="check" />Lu <span class="touche" aria-hidden="true">l</span>
		</button>
		<button class="bouton" name="action" value="plus_tard">
			<Icone nom="horloge" />{libellePlus} <span class="touche" aria-hidden="true">p</span>
		</button>
		<button class="bouton" name="action" value="pas_interesse">
			<Icone nom="masquer" />Pas intéressé <span class="touche" aria-hidden="true">x</span>
		</button>
	{/if}
</form>
