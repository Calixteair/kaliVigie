<script lang="ts">
	import type { Chemin } from '#lib/client/filtres-ui';
	import { resolve } from '$app/paths';
	import { balayage } from '#lib/client/gestes';
	import { age, pluriel } from '#lib/client/format';
	import { CRITICITES } from '#lib/client/libelles';
	import type { ActionTri, SujetLigne } from '#lib/types';
	import ActionsTri from './ActionsTri.svelte';
	import Fiabilite from './Fiabilite.svelte';
	import Icone from './Icone.svelte';
	import TexteId from './TexteId.svelte';

	interface Props {
		sujet: SujetLigne;
		selectionnee: boolean;
		noms: Record<string, string>;
		maintenant: number;
		dansPlusTard: boolean;
		/** Affiche « Urgent » dans la ligne (utile quand le tri ne regroupe pas les urgents). */
		marqueUrgent: boolean;
		recherche: string;
		href: Chemin;
		surOuvrir: (id: number) => void;
		surDecision: (id: number, action: ActionTri) => void;
	}
	let {
		sujet: s,
		selectionnee,
		noms,
		maintenant,
		dansPlusTard,
		marqueUrgent,
		recherche,
		href,
		surOuvrir,
		surDecision
	}: Props = $props();

	const compacte = $derived(!s.aResume);
	const domaines = $derived(s.domaines.map((d) => noms[d] ?? d).join(', '));
	const pied = $derived(
		compacte ? (s.source ?? 'Source inconnue') : pluriel(s.nbSources, 'source', 'sources')
	);
	const alertes = $derived(
		[s.revendication ? 'Revendication non confirmée.' : null, s.avertissement].filter(
			(t): t is string => Boolean(t)
		)
	);

	function ouvrir(e: MouseEvent) {
		if (e.metaKey || e.ctrlKey || e.shiftKey || e.button > 0) return;
		if ((e.target as Element).closest('form, button')) return;
		e.preventDefault();
		surOuvrir(s.id);
	}
</script>

<li
	class="ligne"
	class:selectionnee
	class:compacte
	class:deja-vu={!s.depuisVisite}
	data-id={s.id}
	use:balayage={{ surDecision: (action) => surDecision(s.id, action) }}
>
	<div class="ligne-fond" aria-hidden="true">
		<span class="fond-lu"><Icone nom="check" />Lu</span>
		<span class="fond-plus">Plus tard<Icone nom="horloge" /></span>
	</div>
	<!-- Le clic sur toute la ligne est un confort à la souris : le lien du titre reste le chemin clavier. -->
	<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
	<div class="ligne-corps" onclick={ouvrir}>
		{#if s.depuisVisite}<span class="point-nouveau" title="Nouveau depuis ta dernière visite"
			></span>{/if}
		<div class="ligne-meta">
			<Fiabilite valeur={s.fiabilite} />
			{#if marqueUrgent && s.urgent}
				<span class="urgent-marque"><Icone nom="drapeau" petite />Urgent</span>
			{/if}
			{#if s.concerne}<span class="concerne-marque">Te concerne</span>{/if}
			{#if s.criticite}
				<span class="crit-marque">Criticité {CRITICITES[s.criticite].toLowerCase()}</span>
			{/if}
			<span class="dom">{domaines}<span class="srcs-meta">&nbsp;· {pied}</span></span>
			<span class="age">{age(s.derniereActivite, maintenant)}</span>
		</div>
		<h3 class="titre">
			<a href={resolve(href)} data-ligne-lien aria-current={selectionnee ? 'true' : undefined}>
				<TexteId texte={s.titre} />
			</a>
		</h3>
		{#if s.extrait}<p class="resume">{s.extrait}</p>{/if}
		{#if s.nouveau}
			<p class="nouveau-txt">Nouveau : <TexteId texte={s.nouveau.description} /></p>
		{/if}
		{#each alertes as texte (texte)}
			<p class="alerte"><Icone nom="info" petite /><span>{texte}</span></p>
		{/each}
		<div class="ligne-pied">
			<span class="srcs-pied">{pied}</span>
			<ActionsTri sujet={s.id} {recherche} {dansPlusTard} variante="ligne" {surDecision} />
		</div>
	</div>
</li>
