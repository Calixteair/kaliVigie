<script lang="ts">
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { utilisateurDe } from '#lib/client/utilisateur';
	// Barre latérale (1280 px et plus) : À trier, Plus tard, domaines, vues, Réglages.
	import { avecStatut, lienFlux, unSeulDomaine } from '#lib/client/filtres-ui';
	import type { Filtres, Flux } from '#lib/types';
	import Deconnexion from './Deconnexion.svelte';
	import Vues from './Vues.svelte';

	interface Props {
		flux: Flux | null;
		domaines: { id: string; nom: string; compte?: number }[];
		filtres: Filtres;
		recherche: string;
		surReglages: boolean;
	}
	let { flux, domaines, filtres, recherche, surReglages }: Props = $props();

	const nomUtilisateur = $derived(utilisateurDe(page.data).nom);
	const domaineCourant = $derived(filtres.domaines?.length === 1 ? filtres.domaines[0] : null);
	const surPlusTard = $derived(filtres.statut?.length === 1 && filtres.statut[0] === 'plus_tard');
	const surATrier = $derived(!surReglages && !filtres.statut?.length && !domaineCourant);
</script>

<nav class="lateral" aria-label="Navigation">
	<div class="lat-groupe">
		<a
			class="lat-item"
			href={resolve(lienFlux(avecStatut(filtres, undefined)))}
			aria-current={surATrier ? 'page' : undefined}
		>
			À trier
			<span class="lat-fin">
				{#if flux}<span class="nb">{flux.compteurs.aTrier}</span>{/if}<span
					class="touche"
					aria-hidden="true"
				>
					0
				</span>
			</span>
		</a>
		<a
			class="lat-item"
			href={resolve(lienFlux(avecStatut(filtres, ['plus_tard'])))}
			aria-current={!surReglages && surPlusTard ? 'page' : undefined}
		>
			Plus tard
			<span class="lat-fin">
				{#if flux}<span class="nb">{flux.compteurs.plusTard}</span>{/if}
			</span>
		</a>
	</div>
	<div class="lat-groupe">
		<p class="lat-titre">Domaines</p>
		{#each domaines as d, i (d.id)}
			<a
				class="lat-item"
				href={resolve(lienFlux(unSeulDomaine(filtres, d.id)))}
				aria-current={!surReglages && domaineCourant === d.id ? 'page' : undefined}
			>
				{d.nom}
				<span class="lat-fin">
					{#if d.compte !== undefined}<span class="nb">{d.compte}</span>{/if}<span
						class="touche"
						aria-hidden="true"
					>
						{i + 1}
					</span>
				</span>
			</a>
		{/each}
	</div>
	{#if flux}
		<div class="lat-groupe">
			<p class="lat-titre">Vues</p>
			<Vues vues={flux.vues} {filtres} {recherche} />
		</div>
	{/if}
	<div class="lat-groupe lat-bas">
		<a class="lat-item" href={resolve('/reglages')} aria-current={surReglages ? 'page' : undefined}>
			Réglages
		</a>
		{#if nomUtilisateur}<p class="lat-utilisateur">{nomUtilisateur}</p>{/if}
		<Deconnexion classe="lat-item" />
	</div>
</nav>
