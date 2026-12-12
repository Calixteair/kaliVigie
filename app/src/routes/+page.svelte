<script lang="ts">
	import { resolve } from '$app/paths';
	import { goto } from '$app/navigation';
	import { navigating, page } from '$app/state';
	import { MediaQuery } from 'svelte/reactivity';
	import { tick } from 'svelte';
	import { annulation } from '#lib/client/annuler.svelte';
	import { commandeDeTouche, decrireCible, type Commande } from '#lib/client/clavier';
	import { ControleurFlux } from '#lib/client/flux.svelte';
	import {
		avecStatut,
		lienAction,
		lienFlux,
		nbFiltresActifs,
		unSeulDomaine
	} from '#lib/client/filtres-ui';
	import { recherche } from '#lib/client/recherche.svelte';
	import Coque from '#lib/composants/Coque.svelte';
	import DetailSujet from '#lib/composants/DetailSujet.svelte';
	import EnteteListe from '#lib/composants/EnteteListe.svelte';
	import Etat, { type CleEtat } from '#lib/composants/Etat.svelte';
	import Lateral from '#lib/composants/Lateral.svelte';
	import ListeSujets from '#lib/composants/ListeSujets.svelte';
	import RechercheRapide from '#lib/composants/RechercheRapide.svelte';
	import Squelettes from '#lib/composants/Squelettes.svelte';
	import Toast from '#lib/composants/Toast.svelte';
	import Vues from '#lib/composants/Vues.svelte';
	import type { SujetLigne } from '#lib/types';

	let { data } = $props();

	const large = new MediaQuery('min-width: 1024px');
	const flux = $derived(data.flux);
	const filtres = $derived(data.filtres);
	const ctrl = new ControleurFlux(
		() => ({ sujets: data.flux.sujets, detail: data.detail }),
		() => large.current
	);
	let panneauOuvert = $state(false);
	let maintenant = $state(Date.now());

	const noms = $derived(Object.fromEntries(flux.domaines.map((d) => [d.id, d.nom])));
	const domainesActifs = $derived(flux.domaines.filter((d) => d.actif));
	const dansPlusTard = $derived(filtres.statut?.length === 1 && filtres.statut[0] === 'plus_tard');
	const recherchePage = $derived(page.url.search);
	// Après un tri sans JavaScript, le serveur renvoie `?annulable=<id>` : on propose d'annuler.
	const annulable = $derived.by(() => {
		const brut = page.url.searchParams.get('annulable');
		return brut !== null && /^\d{1,12}$/.test(brut) ? brut : null;
	});
	const sujets = $derived(ctrl.sujets);
	const enChargement = $derived(navigating.to !== null && navigating.to.url.pathname === '/');
	const numeroPage = $derived(Math.max(1, Number(page.url.searchParams.get('page')) || 1));
	const sansDetail = $derived(sujets.length === 0);

	$effect(() => {
		void data;
		ctrl.synchroniser();
	});

	const cleEtat = $derived.by<CleEtat>(() => {
		if (flux.domaines.every((d) => !d.actif)) return 'premier';
		// L'onglet « Plus tard » est un statut filtré, mais pas un filtre que l'utilisateur a ajouté.
		const autres = dansPlusTard ? { ...filtres, statut: undefined } : filtres;
		if (nbFiltresActifs(autres) || filtres.domaines?.length) return 'aucun';
		if (dansPlusTard) return 'plus-tard-vide';
		return flux.visitePrecedente ? 'tout-trie' : 'vide';
	});

	function focaliserLigne(id: number | null) {
		void tick().then(() => {
			const lien = document.querySelector<HTMLElement>(`[data-id="${id}"] [data-ligne-lien]`);
			lien?.focus({ preventScroll: true });
			lien?.closest('li')?.scrollIntoView({ block: 'nearest' });
		});
	}

	function ouvrir(id: number) {
		ctrl.choisir(id, true);
		void tick().then(() => document.getElementById('detail-titre')?.focus({ preventScroll: true }));
	}

	function fermer() {
		const id = ctrl.sel;
		ctrl.fermer();
		focaliserLigne(id);
	}

	function deplacer(delta: number) {
		ctrl.deplacer(delta);
		if (!ctrl.detailOuvert) focaliserLigne(ctrl.sel);
	}

	function surResultat(s: SujetLigne) {
		const statut = s.statut === 'a_trier' ? undefined : [s.statut];
		void goto(resolve(lienFlux(avecStatut({}, statut), s.id)));
	}

	function allerDomaine(rang: number) {
		const d = rang === 0 ? null : domainesActifs[rang - 1];
		if (rang === 0 || d) void goto(resolve(lienFlux(unSeulDomaine(filtres, d?.id ?? null))));
	}

	function executer(c: Commande) {
		const id = ctrl.detailOuvert ? (ctrl.detail?.id ?? ctrl.sel) : ctrl.sel;
		const aiguillage: Record<Commande['type'], () => void> = {
			suivant: () => deplacer(1),
			precedent: () => deplacer(-1),
			ouvrir: () => ctrl.sel !== null && ouvrir(ctrl.sel),
			decider: () =>
				c.type === 'decider' && id !== null && ctrl.decider(id, c.action, dansPlusTard),
			annuler: () => annulation.courant?.sujet != null && ctrl.annuler(annulation.courant.sujet),
			filtres: () => (panneauOuvert = !panneauOuvert),
			recherche: () => (recherche.ouverte = true),
			domaine: () => c.type === 'domaine' && allerDomaine(c.rang),
			echap: () => {
				if (panneauOuvert) panneauOuvert = false;
				else if (ctrl.detailOuvert && !large.current) fermer();
			}
		};
		aiguillage[c.type]();
	}

	function surTouche(e: KeyboardEvent) {
		const c = commandeDeTouche(e, {
			cible: decrireCible(e.target),
			surcoucheOuverte: recherche.ouverte
		});
		if (!c) return;
		if (c.type === 'echap' && !panneauOuvert && !(ctrl.detailOuvert && !large.current)) return;
		e.preventDefault();
		executer(c);
	}

	$effect(() => {
		const id = setInterval(() => (maintenant = Date.now()), 60_000);
		return () => clearInterval(id);
	});
</script>

<svelte:head><title>kaliVigie</title></svelte:head>
<svelte:window onkeydown={surTouche} />

<Coque {panneauOuvert} {sansDetail}>
	{#snippet lateral()}
		<Lateral
			{flux}
			domaines={domainesActifs}
			{filtres}
			recherche={recherchePage}
			surReglages={false}
		/>
	{/snippet}
	{#snippet liste()}
		<div class="sr" role="status" aria-live="polite">{ctrl.annonce}</div>
		{#if cleEtat === 'premier'}
			<div class="page">
				<Etat cle="premier">
					{#snippet actions()}
						<a class="bouton principal" href={resolve('/reglages')}>Choisir mes domaines</a>
					{/snippet}
				</Etat>
			</div>
		{:else}
			{#if annulable}
				<form
					class="annulation-sans-js"
					method="POST"
					action={lienAction(recherchePage, 'annuler')}
				>
					<p>Décision enregistrée.</p>
					<input type="hidden" name="sujet" value={annulable} />
					<button class="bouton">Annuler</button>
				</form>
			{/if}
			<EnteteListe {flux} {filtres} {noms} total={flux.total} bind:panneauOuvert />
			<div class="page">
				{#if enChargement}
					<Squelettes />
				{:else if sujets.length}
					<ListeSujets
						{sujets}
						selection={ctrl.sel}
						{noms}
						{maintenant}
						visitePrecedente={flux.visitePrecedente}
						{filtres}
						recherche={recherchePage}
						{dansPlusTard}
						surOuvrir={ouvrir}
						surDecision={(id, action) => ctrl.decider(id, action, dansPlusTard)}
					/>
					{#if flux.total > flux.sujets.length}
						<nav class="pagination" aria-label="Pages de résultats">
							{#if numeroPage > 1}
								<a class="voir-plus" href={resolve(lienFlux(filtres, null, '', numeroPage - 1))}>
									Page précédente
								</a>
							{/if}
							{#if numeroPage * 50 < flux.total}
								<a class="voir-plus" href={resolve(lienFlux(filtres, null, '', numeroPage + 1))}>
									Voir la suite ({flux.total} sujets au total)
								</a>
							{/if}
						</nav>
					{/if}
				{:else}
					<Etat cle={cleEtat}>
						{#snippet actions()}
							{#if cleEtat === 'aucun'}
								<a class="bouton principal" href={resolve('/')}>Tout effacer</a>
							{:else if cleEtat === 'plus-tard-vide'}
								<a class="bouton principal" href={resolve('/')}>Retour aux sujets à trier</a>
							{:else}
								{#if flux.compteurs.plusTard}
									<a class="bouton principal" href={resolve(lienFlux({ statut: ['plus_tard'] }))}>
										Voir Plus tard ({flux.compteurs.plusTard})
									</a>
								{/if}
								<a class="bouton" href={resolve('/reglages')}>Régler les domaines</a>
							{/if}
						{/snippet}
					</Etat>
				{/if}
			</div>
		{/if}
	{/snippet}
	{#snippet detail()}
		<aside
			class="detail"
			class:ouvert={ctrl.detailOuvert}
			class:sans-sujet={sansDetail}
			aria-label="Détail du sujet"
			data-detail
			inert={!ctrl.detailOuvert && !large.current}
		>
			{#if ctrl.detail && !sansDetail}
				<DetailSujet
					sujet={ctrl.detail}
					{noms}
					{maintenant}
					position={ctrl.position}
					recherche={recherchePage}
					{dansPlusTard}
					surFermer={fermer}
					surDeplacer={deplacer}
					surDecision={(id, action) => ctrl.decider(id, action, dansPlusTard)}
				/>
			{:else if ctrl.erreurDetail}
				<p class="detail-vide" role="alert">
					Impossible de charger ce sujet. Réessaie dans un instant.
				</p>
			{:else}
				<p class="detail-vide">Sélectionne un sujet pour le lire ici.</p>
			{/if}
		</aside>
	{/snippet}
</Coque>

<div class="menu-vues" id="menu-vues" popover aria-label="Vues enregistrées">
	<Vues vues={flux.vues} {filtres} recherche={recherchePage} />
</div>
<RechercheRapide bind:ouverte={recherche.ouverte} {filtres} {noms} surChoisir={surResultat} />
<Toast surAnnuler={(id) => ctrl.annuler(id)} />
