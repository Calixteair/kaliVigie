<script lang="ts">
	import { avertissementsDe, raisonsCriticite } from '#lib/client/avertissements';
	import { age, dateCourte, phraseDeRaisons, urlSure } from '#lib/client/format';
	import {
		CRITICITES,
		FIABILITE,
		NIVEAUX_SOURCE,
		cleFiabilite,
		origineEnClair
	} from '#lib/client/libelles';
	import type { ActionTri, SujetDetail } from '#lib/types';
	import ActionsTri from './ActionsTri.svelte';
	import Fiabilite from './Fiabilite.svelte';
	import Icone from './Icone.svelte';
	import ResumeSujet from './ResumeSujet.svelte';
	import TexteId from './TexteId.svelte';

	interface Props {
		sujet: SujetDetail;
		noms: Record<string, string>;
		maintenant: number;
		position: string;
		recherche: string;
		dansPlusTard: boolean;
		surFermer: () => void;
		surDeplacer: (delta: number) => void;
		surDecision: (id: number, action: ActionTri) => void;
	}
	let {
		sujet: s,
		noms,
		maintenant,
		position,
		recherche,
		dansPlusTard,
		surFermer,
		surDeplacer,
		surDecision
	}: Props = $props();

	const f = $derived(FIABILITE[cleFiabilite(s.fiabilite)]);
	const raisons = $derived(phraseDeRaisons(s.fiabiliteRaisons));
	const avertissements = $derived(avertissementsDe(s));
	const raisonsExposition = $derived(raisonsCriticite(s));
	const domaines = $derived(s.domaines.map((d) => noms[d] ?? d).join(', '));
</script>

<div class="detail-barre">
	<button
		class="bouton-icone"
		data-fermer
		type="button"
		aria-label="Fermer le détail"
		title="Fermer (Échap)"
		onclick={surFermer}
	>
		<Icone nom="fermer" />
	</button>
	<span class="pos">{position}</span>
	<button
		class="bouton-icone"
		type="button"
		aria-label="Sujet précédent"
		title="Précédent (k)"
		onclick={() => surDeplacer(-1)}
	>
		<Icone nom="haut" />
	</button>
	<button
		class="bouton-icone"
		type="button"
		aria-label="Sujet suivant"
		title="Suivant (j)"
		onclick={() => surDeplacer(1)}
	>
		<Icone nom="bas" />
	</button>
</div>
<div class="detail-corps">
	<header class="detail-entete">
		<div class="detail-meta">
			{#if s.urgent}<span class="urgent-marque"><Icone nom="drapeau" petite />Urgent</span>{/if}
			<span>{domaines}</span>
			<span>{age(s.derniereActivite, maintenant)}</span>
			{#if s.relectureStatut === 'ok'}<span>Relu, rien à signaler</span>{/if}
			{#if s.criticite}<span>Criticité {CRITICITES[s.criticite].toLowerCase()}</span>{/if}
			{#if s.concerne}<span>Te concerne</span>{/if}
		</div>
		<h1 tabindex="-1" id="detail-titre"><TexteId texte={s.titre} /></h1>
	</header>

	<div class="fiab-bloc">
		<Fiabilite valeur={s.fiabilite} />
		{#if raisons}<p>{raisons}</p>{/if}
		<p class="gloss">{f.gloss}</p>
	</div>
	{#if raisonsExposition.length}
		<div class="fiab-bloc crit-bloc">
			<p class="crit-titre">
				{s.criticite ? `Criticité ${CRITICITES[s.criticite].toLowerCase()}` : 'Exposition'}
			</p>
			<ul class="raisons">
				{#each raisonsExposition as r (r)}<li>{r}</li>{/each}
			</ul>
		</div>
	{/if}
	{#if avertissements.length}
		<div class="avertissements" role="group" aria-label="Avertissements">
			{#each avertissements as a (a.titre)}
				<p class="avert"><Icone nom="info" /><span><strong>{a.titre}</strong> {a.corps}</span></p>
			{/each}
		</div>
	{/if}

	<section class="sec" aria-labelledby="h-resume">
		<h2 id="h-resume">Résumé</h2>
		{#key s.id}<ResumeSujet sujet={s} />{/key}
	</section>

	{#if s.evenements.length}
		<section class="sec" aria-labelledby="h-chrono">
			<h2 id="h-chrono">Ce qui a changé</h2>
			<ol class="chrono">
				{#each s.evenements as e, i (i)}
					<li class:ancien={!(i === 0 && s.depuisVisite)}>
						<span class="quand">{dateCourte(e.date)}</span>
						<span class="quoi"><TexteId texte={e.description} /></span>
					</li>
				{/each}
			</ol>
		</section>
	{/if}

	<section class="sec" aria-labelledby="h-sources">
		<h2 id="h-sources">Sources <span class="nb">{s.articles.length}</span></h2>
		<ol class="sources">
			{#each s.articles as a (a.id)}
				<li class="source">
					<p class="t">
						{#if a.url}
							<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- lien externe vers l'article -->
							<a href={urlSure(a.url)} target="_blank" rel="noopener noreferrer">
								<TexteId texte={a.titre} /><span class="sr"> (nouvel onglet)</span>
							</a>
						{:else}
							<TexteId texte={a.titre} />
						{/if}
					</p>
					<p class="m">
						<b>{a.source}</b>
						<span>{NIVEAUX_SOURCE[a.niveau]?.libelle ?? a.niveau}</span>
						{#if origineEnClair(a.origine)}<span>{origineEnClair(a.origine)}</span>{/if}
						<span>{dateCourte(a.date)}</span>
					</p>
					{#if a.extrait}<p class="ex">{a.extrait}</p>{/if}
				</li>
			{/each}
		</ol>
		<details class="legende">
			<summary>Que veulent dire ces niveaux ?</summary>
			<dl>
				{#each Object.values(NIVEAUX_SOURCE) as n (n.libelle)}
					<dt>{n.libelle}</dt>
					<dd>{n.gloss}</dd>
				{/each}
			</dl>
		</details>
	</section>
</div>
<ActionsTri sujet={s.id} {recherche} {dansPlusTard} variante="detail" {surDecision} />
