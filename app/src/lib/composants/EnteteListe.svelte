<script lang="ts">
	import { resolve } from '$app/paths';
	// Barre de la liste : onglets, domaines, bouton de filtres, tri, puces actives.
	import {
		avecStatut,
		lienFlux,
		nbFiltresActifs,
		puces,
		toutEffacer,
		unSeulDomaine
	} from '#lib/client/filtres-ui';
	import { pluriel } from '#lib/client/format';
	import type { Filtres, Flux } from '#lib/types';
	import Icone from './Icone.svelte';
	import PanneauFiltres from './PanneauFiltres.svelte';

	interface Props {
		flux: Flux;
		filtres: Filtres;
		noms: Record<string, string>;
		total: number;
		panneauOuvert: boolean;
	}
	let { flux, filtres, noms, total, panneauOuvert = $bindable() }: Props = $props();

	const actifs = $derived(nbFiltresActifs(filtres));
	const listePuces = $derived(puces(filtres, noms, flux.sources));
	const domainesActifs = $derived(flux.domaines.filter((d) => d.actif));
	const domaineCourant = $derived(filtres.domaines?.length === 1 ? filtres.domaines[0] : null);
	const surPlusTard = $derived(filtres.statut?.length === 1 && filtres.statut[0] === 'plus_tard');
	const surATrier = $derived(!filtres.statut?.length);
	const lien = (f: Filtres) => lienFlux(f);

	function basculerPanneau(e: MouseEvent) {
		e.preventDefault();
		panneauOuvert = !panneauOuvert;
	}
</script>

<div class="filtres" id="liste">
	<div class="page filtres-in">
		<div class="rangee-onglets">
			<nav class="onglets" aria-label="Sujets à trier ou mis de côté">
				<a
					class="onglet"
					href={resolve(lien(avecStatut(filtres, undefined)))}
					aria-current={surATrier ? 'page' : undefined}
				>
					À trier <span class="nb">{flux.compteurs.aTrier}</span>
				</a>
				<a
					class="onglet"
					href={resolve(lien(avecStatut(filtres, ['plus_tard'])))}
					aria-current={surPlusTard ? 'page' : undefined}
				>
					Plus tard <span class="nb">{flux.compteurs.plusTard}</span>
				</a>
			</nav>
			<button class="btn-vues" type="button" popovertarget="menu-vues">
				<Icone nom="vues" petite />Vues
			</button>
		</div>
		<nav class="domaines" aria-label="Filtrer par domaine">
			<a
				class="puce"
				href={resolve(lien(unSeulDomaine(filtres, null)))}
				aria-current={domaineCourant === null ? 'true' : undefined}
				data-sveltekit-noscroll
				data-sveltekit-keepfocus
			>
				Tous <span class="nb">{flux.compteurs.aTrier}</span><span class="touche" aria-hidden="true">
					0
				</span>
			</a>
			{#each domainesActifs as d, i (d.id)}
				<a
					class="puce"
					href={resolve(lien(unSeulDomaine(filtres, d.id)))}
					aria-current={domaineCourant === d.id ? 'true' : undefined}
					data-sveltekit-noscroll
					data-sveltekit-keepfocus
				>
					{d.nom} <span class="nb">{d.compte}</span><span class="touche" aria-hidden="true">
						{i + 1}
					</span>
				</a>
			{/each}
		</nav>
		<div class="rangee-outils">
			<a
				class="btn-filtres"
				href="#panneau"
				aria-expanded={panneauOuvert}
				aria-controls="panneau"
				onclick={basculerPanneau}
			>
				<Icone nom="filtres" petite />Filtres{#if actifs}<span class="badge">
						<span class="sr">{actifs} actifs</span><span aria-hidden="true">{actifs}</span>
					</span>{/if}<span class="touche" aria-hidden="true">f</span>
			</a>
			{#if !listePuces.length}
				<span class="compte" role="status">{pluriel(total, 'sujet', 'sujets')}</span>
			{/if}
			<nav class="tri" aria-label="Trier par">
				<a
					href={resolve(lien({ ...filtres, tri: undefined }))}
					aria-current={filtres.tri !== 'recent' ? 'true' : undefined}
					data-sveltekit-noscroll
					data-sveltekit-keepfocus
				>
					Importance
				</a>
				<a
					href={resolve(lien({ ...filtres, tri: 'recent' }))}
					aria-current={filtres.tri === 'recent' ? 'true' : undefined}
					data-sveltekit-noscroll
					data-sveltekit-keepfocus
				>
					Plus récent
				</a>
			</nav>
		</div>
		{#if listePuces.length}
			<div class="puces-zone">
				<ul class="puces-actives" aria-label="Filtres actifs">
					{#each listePuces as p (p.libelle)}
						<li>
							<span class="puce-active">
								{p.libelle}<a
									href={resolve(lien(p.sans))}
									aria-label="Retirer le filtre {p.libelle}"
									data-sveltekit-noscroll
									data-sveltekit-keepfocus
								>
									<Icone nom="fermer" petite />
								</a>
							</span>
						</li>
					{/each}
				</ul>
				<p class="puces-bilan" role="status">
					<span>{pluriel(total, 'résultat', 'résultats')}</span>
					<a
						class="lien-bouton"
						href={resolve(lien(toutEffacer(filtres)))}
						data-sveltekit-noscroll
						data-sveltekit-keepfocus
					>
						Tout effacer
					</a>
					<button class="lien-bouton" type="button" popovertarget="menu-vues">
						Enregistrer cette vue
					</button>
				</p>
			</div>
		{/if}
	</div>
</div>
<div class="page panneau-zone" hidden={!panneauOuvert} data-ouvert={panneauOuvert}>
	<PanneauFiltres
		{filtres}
		sources={flux.sources}
		origines={flux.origines}
		{total}
		surFermer={() => (panneauOuvert = false)}
	/>
</div>
