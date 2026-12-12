<script lang="ts">
	// Menu compte de la barre du haut, sous 1280 px (au-delà, la barre latérale porte la déconnexion).
	import Deconnexion from './Deconnexion.svelte';

	let { nom }: { nom: string } = $props();
	const initiale = $derived(nom.trim().charAt(0).toUpperCase() || '?');
</script>

<details class="menu-compte">
	<summary class="compte-bouton" aria-label="Compte{nom ? ` de ${nom}` : ''}">
		<span aria-hidden="true">{initiale}</span>
	</summary>
	<div class="compte-menu">
		{#if nom}<p class="compte-nom">{nom}</p>{/if}
		<Deconnexion classe="bouton" />
	</div>
</details>
