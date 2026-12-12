<script lang="ts">
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import Etat, { type CleEtat } from '#lib/composants/Etat.svelte';

	const ETATS: Record<number, CleEtat> = { 401: 'session', 403: 'refuse', 404: 'introuvable' };

	const statut = $derived(page.status);
	const cle = $derived<CleEtat>(ETATS[statut] ?? (statut >= 500 ? 'serveur' : 'requete'));

	// 401 : la page de connexion est une route serveur, donc une vraie navigation (pas le routeur).
	onMount(() => {
		if (page.status === 401) location.assign('/auth/login');
	});
</script>

<svelte:head><title>Erreur {statut} · kaliVigie</title></svelte:head>

<main id="contenu" class="page">
	<Etat {cle}>
		{#snippet actions()}
			{#if cle === 'session'}
				<a class="bouton principal" href={resolve('/auth/login')}>Se reconnecter</a>
			{:else}
				<a class="bouton principal" href={resolve('/')}>Retour au flux</a>
			{/if}
		{/snippet}
	</Etat>
</main>
