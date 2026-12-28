<script lang="ts">
	import { messageErreur } from '#lib/client/erreurs';
	import { utilisateurDe } from '#lib/client/utilisateur';
	import { FIABILITE, NIVEAUX_VEILLE } from '#lib/client/libelles';
	import Coque from '#lib/composants/Coque.svelte';
	import Deconnexion from '#lib/composants/Deconnexion.svelte';
	import DomaineReglage from '#lib/composants/DomaineReglage.svelte';
	import Fiabilite from '#lib/composants/Fiabilite.svelte';
	import Inventaire from '#lib/composants/Inventaire.svelte';
	import Lateral from '#lib/composants/Lateral.svelte';
	import NotificationsReglage from '#lib/composants/NotificationsReglage.svelte';

	let { data, form } = $props();
	const utilisateur = $derived(utilisateurDe(data));
	const actifs = $derived(data.domaines.filter((d) => d.actif));
</script>

<svelte:head><title>Réglages · kaliVigie</title></svelte:head>

<Coque>
	{#snippet lateral()}
		<Lateral flux={null} domaines={actifs} filtres={{}} recherche="" surReglages={true} />
	{/snippet}
	{#snippet liste()}
		<div class="reglages-coque">
			<div class="reglages">
				<h1>Domaines</h1>
				<p class="intro">Active un domaine et choisis la quantité de sujets qui remontent.</p>
				<ul>
					{#each data.domaines as d (d.id)}<DomaineReglage domaine={d} />{/each}
				</ul>
				{#if data.notifications}<NotificationsReglage
						preferences={data.notifications}
						erreurServeur={form?.action === 'notifications' ? messageErreur(form) : null}
					/>{/if}
				<Inventaire
					inventaire={data.inventaire}
					erreur={form?.action === 'notifications' ? null : messageErreur(form)}
					admin={utilisateur.admin}
				/>
				<section class="compte-reglage" aria-labelledby="h-compte">
					<h2 id="h-compte">Compte</h2>
					{#if utilisateur.nom}<p class="intro">Connecté en tant que {utilisateur.nom}.</p>{/if}
					<div class="deconnexion"><Deconnexion /></div>
				</section>
			</div>
			<aside class="aide" aria-label="Repères">
				<h2>Quantité</h2>
				<dl>
					{#each Object.values(NIVEAUX_VEILLE) as n (n.libelle)}
						<dt>{n.libelle}</dt>
						<dd>{n.expl}</dd>
					{/each}
				</dl>
				<h2>Fiabilité</h2>
				<dl>
					{#each Object.entries(FIABILITE) as [cle, f] (cle)}
						<dt><Fiabilite valeur={cle === 'non_evaluee' ? null : (cle as 'verte')} /></dt>
						<dd>{f.gloss}</dd>
					{/each}
				</dl>
			</aside>
		</div>
	{/snippet}
</Coque>
