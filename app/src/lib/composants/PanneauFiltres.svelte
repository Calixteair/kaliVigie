<script lang="ts">
	import { resolve } from '$app/paths';
	// Panneau de filtres intégré (jamais modal). Chaque choix est un lien : ça marche sans JS.
	import {
		basculerOption,
		basculerValeur,
		lienFlux,
		nbFiltresActifs,
		poserPeriode,
		toutEffacer,
		type CleBascule
	} from '#lib/client/filtres-ui';
	import { pluriel } from '#lib/client/format';
	import { CRITICITES, origineEnClair, PERIODES, STATUTS } from '#lib/client/libelles';
	import type { Criticite, Fiabilite, Filtres, Flux } from '#lib/types';
	import FiabilitePastille from './Fiabilite.svelte';
	import Icone from './Icone.svelte';
	import LienChoix from './LienChoix.svelte';

	interface Props {
		filtres: Filtres;
		sources: Flux['sources'];
		origines: Flux['origines'];
		total: number;
		surFermer: () => void;
	}
	let { filtres, sources, origines, total, surFermer }: Props = $props();

	const lien = (f: Filtres) => lienFlux(f, null, '#panneau');
	const FIABILITES: (Fiabilite | 'non_evaluee')[] = ['verte', 'orange', 'rouge', 'non_evaluee'];
	const OPTIONS: [CleBascule, string][] = [
		['urgent', 'Urgent seulement'],
		['concerne', 'Te concerne seulement'],
		['urgentOuConcerne', 'Urgent ou te concerne']
	];
	const actifs = $derived(nbFiltresActifs(filtres));
	function fermer(e: MouseEvent) {
		e.preventDefault();
		surFermer();
	}
	const nbChoisies = (n: number | undefined) => (n ? pluriel(n, 'choisie', 'choisies') : '');
</script>

{#snippet bascule(cle: CleBascule, libelle: string)}
	<LienChoix href={lien(basculerOption(filtres, cle))} actif={Boolean(filtres[cle])}>
		{libelle}
	</LienChoix>
{/snippet}

<section class="panneau-filtres" id="panneau" aria-label="Filtres">
	<div class="pf-tete">
		<h2>Filtres</h2>
		<a class="bouton-icone" href="#liste" aria-label="Fermer les filtres" onclick={fermer}>
			<Icone nom="fermer" />
		</a>
	</div>
	<div class="pf-grille">
		<fieldset class="pf-groupe">
			<legend>Fiabilité</legend>
			<div class="pf-choix">
				{#each FIABILITES as v (v)}
					<LienChoix
						href={lien(basculerValeur(filtres, 'fiabilite', v))}
						actif={Boolean(filtres.fiabilite?.includes(v))}
					>
						<FiabilitePastille valeur={v} />
					</LienChoix>
				{/each}
			</div>
		</fieldset>
		<fieldset class="pf-groupe">
			<legend>Urgence et exposition</legend>
			<div class="pf-choix">
				{#each OPTIONS as [cle, libelle] (cle)}{@render bascule(cle, libelle)}{/each}
				<span class="pf-sep"></span>
				{#each Object.entries(CRITICITES) as [cle, libelle] (cle)}
					<LienChoix
						href={lien(basculerValeur(filtres, 'criticite', cle as Criticite))}
						actif={Boolean(filtres.criticite?.includes(cle as Criticite))}
					>
						{libelle}
					</LienChoix>
				{/each}
			</div>
		</fieldset>
		<fieldset class="pf-groupe">
			<legend>Période</legend>
			<div class="pf-choix">
				{#each PERIODES as [cle, libelle] (cle)}
					<LienChoix
						href={lien(poserPeriode(filtres, cle))}
						actif={(filtres.periode ?? 'tout') === cle}
					>
						{libelle}
					</LienChoix>
				{/each}
			</div>
		</fieldset>
		<fieldset class="pf-groupe">
			<legend>Statut</legend>
			<div class="pf-choix">
				{#each STATUTS as [cle, libelle] (cle)}
					<LienChoix
						href={lien(basculerValeur(filtres, 'statut', cle))}
						actif={Boolean(filtres.statut?.includes(cle))}
					>
						{libelle}
					</LienChoix>
				{/each}
			</div>
		</fieldset>
		<fieldset class="pf-groupe">
			<legend>À vérifier</legend>
			<div class="pf-choix">
				{@render bascule('aVerifier', 'Relecture, contradiction ou vérification incomplète')}
			</div>
		</fieldset>
		<fieldset class="pf-groupe">
			<legend>Couverture</legend>
			<div class="pf-choix">{@render bascule('couverture', '2 sources indépendantes ou plus')}</div>
		</fieldset>
	</div>
	<div class="pf-listes">
		{#if sources.length}
			<details class="pf-liste" open={Boolean(filtres.sources?.length)}>
				<summary>Sources <span class="nb">{nbChoisies(filtres.sources?.length)}</span></summary>
				<div class="pf-choix pf-defile">
					{#each sources as s (s.id)}
						<LienChoix
							href={lien(basculerValeur(filtres, 'sources', s.id))}
							actif={Boolean(filtres.sources?.includes(s.id))}
						>
							{s.nom}
						</LienChoix>
					{/each}
				</div>
			</details>
		{/if}
		{#if origines.length}
			<details class="pf-liste" open={Boolean(filtres.origines?.length)}>
				<summary>
					Origine (géopolitique) <span class="nb">{nbChoisies(filtres.origines?.length)}</span>
				</summary>
				<div class="pf-choix pf-defile">
					{#each origines as o (o)}
						<LienChoix
							href={lien(basculerValeur(filtres, 'origines', o))}
							actif={Boolean(filtres.origines?.includes(o))}
						>
							{origineEnClair(o)}
						</LienChoix>
					{/each}
				</div>
			</details>
		{/if}
	</div>
	<div class="pf-pied">
		{#if actifs}
			<a class="lien-bouton" href={resolve(lien(toutEffacer(filtres)))} data-sveltekit-noscroll>
				Tout effacer
			</a>
		{:else}
			<span class="lien-bouton" aria-disabled="true">Tout effacer</span>
		{/if}
		<span class="pf-compte" role="status">{pluriel(total, 'sujet', 'sujets')}</span>
		<a class="bouton principal" href="#liste" onclick={fermer}>Terminé</a>
	</div>
</section>
