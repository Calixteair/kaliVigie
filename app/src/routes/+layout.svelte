<script lang="ts">
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import { recherche } from '#lib/client/recherche.svelte';
	import { utilisateurDe } from '#lib/client/utilisateur';
	import Icone from '#lib/composants/Icone.svelte';
	import MenuCompte from '#lib/composants/MenuCompte.svelte';
	import '#lib/styles/tokens.css';
	import '#lib/styles/app.css';

	let { children, data } = $props();
	const utilisateur = $derived(utilisateurDe(data));
	const surFlux = $derived(page.url.pathname === '/');
	const surReglages = $derived(page.url.pathname.startsWith('/reglages'));

	// Marque la page hydratée : sans JS, le panneau de filtres s'ouvre par l'ancre (:target).
	onMount(() => document.documentElement.classList.add('js'));
</script>

<a class="lien-evitement" href="#contenu">Aller au contenu</a>

<header class="barre">
	<span class="marque"><span class="marque-lampe" aria-hidden="true"></span>kaliVigie</span>
	{#if surFlux}
		<button
			class="recherche-champ"
			type="button"
			data-recherche-ouvrir
			aria-label="Rechercher (touche /)"
			onclick={() => (recherche.ouverte = !recherche.ouverte)}
		>
			<Icone nom="loupe" /><span class="rc-texte">Rechercher</span><span
				class="touche"
				aria-hidden="true"
			>
				/
			</span>
		</button>
	{/if}
	<nav class="nav" aria-label="Principal">
		<a class="nav-lien" href={resolve('/')} aria-current={surFlux ? 'page' : undefined}>Flux</a>
		<a class="nav-lien" href={resolve('/reglages')} aria-current={surReglages ? 'page' : undefined}>
			Réglages
		</a>
	</nav>
	<MenuCompte nom={utilisateur.nom} />
</header>

{@render children()}
