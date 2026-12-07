<script lang="ts">
	let { data } = $props();
</script>

<svelte:head>
	<title>kaliVigie</title>
</svelte:head>

<main>
	<h1>kaliVigie</h1>
	<p>Veille multi-domaines personnelle.</p>
	<p>Base de données : {data.db ? 'connectée' : 'indisponible'}</p>
</main>

<style>
	main {
		max-width: 40rem;
		margin: 3rem auto;
		padding: 0 1rem;
		font-family: system-ui, sans-serif;
		line-height: 1.5;
	}
</style>
