<script lang="ts">
	// Groupes Urgents, Nouveau depuis ta dernière visite, Déjà vus (ou une seule liste du plus récent).
	import { heure } from '#lib/client/format';
	import { lienFlux } from '#lib/client/filtres-ui';
	import type { ActionTri, Filtres, SujetLigne } from '#lib/types';
	import Icone from './Icone.svelte';
	import LigneSujet from './LigneSujet.svelte';

	interface Props {
		sujets: SujetLigne[];
		selection: number | null;
		noms: Record<string, string>;
		maintenant: number;
		visitePrecedente: string | null;
		filtres: Filtres;
		recherche: string;
		dansPlusTard: boolean;
		surOuvrir: (id: number) => void;
		surDecision: (id: number, action: ActionTri) => void;
	}
	let {
		sujets,
		selection,
		noms,
		maintenant,
		visitePrecedente,
		filtres,
		recherche,
		dansPlusTard,
		surOuvrir,
		surDecision
	}: Props = $props();

	const URGENTS_VISIBLES = 4;
	let urgentsDeplies = $state(false);

	const parDate = $derived(filtres.tri === 'recent');
	const urgents = $derived(parDate || dansPlusTard ? [] : sujets.filter((s) => s.urgent));
	const reste = $derived(sujets.filter((s) => !urgents.includes(s)));
	const nouveaux = $derived(reste.filter((s) => s.depuisVisite));
	const vus = $derived(reste.filter((s) => !s.depuisVisite));
	const urgentsMontres = $derived(urgentsDeplies ? urgents : urgents.slice(0, URGENTS_VISIBLES));
	const cachees = $derived(urgents.length - urgentsMontres.length);
	const depart = $derived(
		visitePrecedente ? `Depuis ta dernière visite, ${heure(visitePrecedente)}` : ''
	);

	const commun = $derived({ noms, maintenant, dansPlusTard, recherche, surOuvrir, surDecision });
	const hrefDe = (id: number) => lienFlux(filtres, id);
</script>

{#snippet lignes(liste: SujetLigne[], marqueUrgent: boolean)}
	<ol>
		{#each liste as s (s.id)}
			<LigneSujet
				sujet={s}
				selectionnee={s.id === selection}
				{marqueUrgent}
				href={hrefDe(s.id)}
				{...commun}
			/>
		{/each}
	</ol>
{/snippet}

{#if parDate}
	<section aria-labelledby="g-recent">
		<h2 class="groupe-titre" id="g-recent">
			Du plus récent au plus ancien <span class="nb">{sujets.length}</span>
		</h2>
		{@render lignes(sujets, true)}
	</section>
{:else}
	{#if urgents.length}
		<section aria-labelledby="g-urgents">
			<h2 class="groupe-titre urgent" id="g-urgents">
				<Icone nom="drapeau" classe="drapeau" />Urgents <span class="nb">{urgents.length}</span>
				<span class="gt-info">Les plus importants d'abord</span>
			</h2>
			{@render lignes(urgentsMontres, false)}
			{#if cachees > 0}
				<button class="voir-plus" type="button" onclick={() => (urgentsDeplies = true)}>
					<Icone nom="bas" petite />Voir les {cachees} autres urgents
				</button>
			{/if}
		</section>
	{/if}
	{#if nouveaux.length}
		<section aria-labelledby="g-nouveaux">
			<h2 class="groupe-titre" id="g-nouveaux">
				Nouveau depuis ta dernière visite <span class="nb">{nouveaux.length}</span>
				{#if depart}<span class="gt-info">{depart}</span>{/if}
			</h2>
			{@render lignes(nouveaux, false)}
		</section>
	{/if}
	{#if vus.length}
		<section aria-labelledby="g-vus">
			<h2 class="groupe-titre vu" id="g-vus">Déjà vus <span class="nb">{vus.length}</span></h2>
			{@render lignes(vus, false)}
		</section>
	{/if}
{/if}
