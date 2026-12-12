<script lang="ts">
	// Résumé : chaque phrase ouvre sa citation et son article source.
	import { urlSure } from '#lib/client/format';
	import { NIVEAUX_SOURCE } from '#lib/client/libelles';
	import type { SujetDetail } from '#lib/types';
	import Icone from './Icone.svelte';
	import TexteId from './TexteId.svelte';

	let { sujet }: { sujet: SujetDetail } = $props();
	let ouverts = $state<number[]>([0]);

	const basculer = (i: number) =>
		(ouverts = ouverts.includes(i) ? ouverts.filter((n) => n !== i) : [...ouverts, i]);
</script>

{#if sujet.resume.length}
	<ol class="phrases">
		{#each sujet.resume as p, i (i)}
			{@const ouvert = ouverts.includes(i)}
			<li class="phrase">
				<button
					type="button"
					aria-expanded={ouvert}
					aria-controls="cit-{i}"
					onclick={() => basculer(i)}
				>
					<span class="num">{i + 1}</span>
					<span class="texte"><TexteId texte={p.phrase} /></span>
					<Icone nom="chevron" classe="chevron" />
				</button>
				<div class="citation" id="cit-{i}" hidden={!ouvert}>
					<blockquote>{p.citation}</blockquote>
					<p class="src">
						<span>
							{p.article.source} · {NIVEAUX_SOURCE[p.article.niveau]?.libelle ?? p.article.niveau}
						</span>
						{#if p.article.url}
							<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- lien externe vers l'article -->
							<a href={urlSure(p.article.url)} target="_blank" rel="noopener noreferrer">
								Lire l'article <Icone nom="externe" petite /><span class="sr">
									(nouvel onglet)
								</span>
							</a>
						{/if}
					</p>
				</div>
			</li>
		{/each}
	</ol>
{:else if sujet.phrasesRetirees > 0}
	<p>
		Le résumé a été écarté : aucune de ses phrases n'a pu être rattachée à une citation vérifiée.
		Les sources ci-dessous font foi.
	</p>
{:else}
	<p>
		Pas encore de résumé. Il est écrit quand un sujet est confirmé par plusieurs sources ou devient
		nouveau. L'extrait de la source est en bas de page.
	</p>
{/if}
