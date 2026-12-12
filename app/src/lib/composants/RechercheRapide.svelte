<script lang="ts">
	// Recherche rapide ancrée en haut, sans fond bloquant. Plein texte côté serveur (/api/recherche).
	import { age } from '#lib/client/format';
	import { filtresVersUrl } from '#lib/filtres';
	import type { Filtres, ResultatRecherche, SujetLigne } from '#lib/types';
	import Fiabilite from './Fiabilite.svelte';
	import Icone from './Icone.svelte';

	interface Props {
		ouverte: boolean;
		filtres: Filtres;
		noms: Record<string, string>;
		surChoisir: (sujet: SujetLigne) => void;
	}
	let { ouverte = $bindable(), filtres, noms, surChoisir }: Props = $props();

	const MAX_AFFICHES = 8;
	const DELAI_MS = 150;
	let q = $state('');
	let actif = $state(0);
	let resultats = $state<ResultatRecherche[]>([]);
	let erreur = $state(false);
	let champ = $state<HTMLInputElement>();
	let racine = $state<HTMLElement>();
	let retour: Element | null = null;
	let minuteur: ReturnType<typeof setTimeout> | undefined;
	let controle: AbortController | undefined;

	const affiches = $derived(resultats.slice(0, MAX_AFFICHES));
	const nbFiltres = $derived(
		(filtres.domaines?.length ?? 0) + (filtres.fiabilite?.length ?? 0) + (filtres.urgent ? 1 : 0)
	);

	async function chercher(texte: string) {
		controle?.abort();
		if (!texte.trim()) {
			resultats = [];
			return;
		}
		controle = new AbortController();
		try {
			const rep = await fetch(`/api/recherche?${filtresVersUrl({ ...filtres, q: texte })}`, {
				signal: controle.signal,
				headers: { accept: 'application/json' }
			});
			if (!rep.ok) throw new Error('recherche');
			resultats = (await rep.json()) as ResultatRecherche[];
			erreur = false;
		} catch (e) {
			if ((e as Error).name !== 'AbortError') erreur = true;
		}
	}

	function surSaisie() {
		actif = 0;
		clearTimeout(minuteur);
		minuteur = setTimeout(() => chercher(q), DELAI_MS);
	}

	function fermer() {
		if (!ouverte) return;
		ouverte = false;
		(retour as HTMLElement | null)?.focus?.({ preventScroll: true });
	}

	function choisir(i: number) {
		const r = affiches[i];
		if (!r) return;
		ouverte = false;
		surChoisir(r.sujet);
	}

	function surTouche(e: KeyboardEvent) {
		const n = affiches.length;
		if (e.key === 'Escape') {
			e.preventDefault();
			e.stopPropagation();
			fermer();
		} else if (e.key === 'ArrowDown' && n) {
			e.preventDefault();
			actif = (actif + 1) % n;
		} else if (e.key === 'ArrowUp' && n) {
			e.preventDefault();
			actif = (actif - 1 + n) % n;
		} else if (e.key === 'Enter') {
			e.preventDefault();
			choisir(actif);
		}
	}

	$effect(() => {
		if (!ouverte) return;
		retour = document.activeElement;
		q = '';
		resultats = [];
		actif = 0;
		champ?.focus();
		const dehors = (e: PointerEvent) => {
			const cible = e.target as Element;
			if (!racine?.contains(cible) && !cible.closest('[data-recherche-ouvrir]')) fermer();
		};
		document.addEventListener('pointerdown', dehors);
		return () => document.removeEventListener('pointerdown', dehors);
	});

	$effect(() => {
		if (ouverte)
			racine?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
	});
</script>

<div
	bind:this={racine}
	class="recherche"
	role="search"
	aria-label="Recherche rapide"
	hidden={!ouverte}
>
	<div class="rech-champ">
		<Icone nom="loupe" />
		<input
			bind:this={champ}
			bind:value={q}
			oninput={surSaisie}
			onkeydown={surTouche}
			type="search"
			role="combobox"
			aria-expanded={affiches.length > 0}
			aria-controls="rech-liste"
			aria-activedescendant={affiches.length ? `rech-${actif}` : undefined}
			aria-label="Rechercher dans les sujets"
			placeholder="Rechercher dans les sujets"
			autocomplete="off"
			spellcheck="false"
		/>
	</div>
	<div class="rech-corps">
		{#if erreur}
			<p class="rech-vide" role="alert">La recherche ne répond pas. Réessaie dans un instant.</p>
		{:else if !q.trim()}
			<p class="rech-vide">
				Tape un mot : titres, résumés, extraits d'articles et noms de sources.
			</p>
		{:else if !affiches.length}
			<p class="rech-vide" role="status">
				Aucun résultat pour « {q} ».{nbFiltres
					? " Les filtres actifs s'appliquent aussi à la recherche."
					: ''}
			</p>
		{:else}
			<ul role="listbox" id="rech-liste" aria-label="Résultats">
				{#each affiches as r, i (r.sujet.id)}
					<!-- svelte-ignore a11y_click_events_have_key_events -->
					<li
						role="option"
						id="rech-{i}"
						aria-selected={i === actif}
						onclick={() => choisir(i)}
						onmousemove={() => (actif = i)}
					>
						<p class="r-titre">{r.sujet.titre}</p>
						<p class="r-meta">
							<Fiabilite valeur={r.sujet.fiabilite} />
							<span>{r.sujet.domaines.map((d) => noms[d] ?? d).join(', ')}</span>
							<span>{age(r.sujet.derniereActivite)}</span>
						</p>
						<!-- Texte déjà échappé côté serveur : seul <mark> est permis (contrat ResultatRecherche). -->
						<!-- eslint-disable-next-line svelte/no-at-html-tags -->
						{#if r.surlignage}<p class="r-extrait">{@html r.surlignage}</p>{/if}
					</li>
				{/each}
			</ul>
		{/if}
	</div>
	<p class="rech-pied">
		{affiches.length ? `${affiches.length} résultats · ` : ''}↑ ↓ pour choisir, Entrée pour ouvrir,
		Échap pour fermer
	</p>
</div>
