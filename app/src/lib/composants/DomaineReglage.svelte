<script lang="ts">
	// Un domaine : interrupteur et niveau Tout / Important / Majeur, chacun dans son formulaire natif.
	import { enhance } from '$app/forms';
	import { DESCRIPTIONS_DOMAINES, NIVEAUX_VEILLE } from '#lib/client/libelles';
	import type { Domaine, Niveau } from '#lib/types';

	let { domaine: d }: { domaine: Domaine } = $props();
	const niveaux = Object.keys(NIVEAUX_VEILLE) as Niveau[];
</script>

<li class="domaine-reglage" class:inactif={!d.actif}>
	<div class="dr-tete">
		<div>
			<p class="dr-nom" id="dr-{d.id}">{d.nom}</p>
			<p class="dr-desc">{DESCRIPTIONS_DOMAINES[d.id] ?? ''}</p>
		</div>
		<form
			method="POST"
			action="?/domaine"
			use:enhance={() =>
				async ({ update }) =>
					update({ reset: false })}
		>
			<input type="hidden" name="pack" value={d.id} />
			<input type="hidden" name="niveau" value={d.niveau} />
			<button
				class="interrupteur"
				name="actif"
				value={d.actif ? 'false' : 'true'}
				role="switch"
				aria-checked={d.actif}
				aria-labelledby="dr-{d.id}"
			></button>
		</form>
	</div>
	<form
		class="niveaux-form"
		method="POST"
		action="?/domaine"
		use:enhance={() =>
			async ({ update }) =>
				update({ reset: false })}
	>
		<input type="hidden" name="pack" value={d.id} />
		<input type="hidden" name="actif" value={String(d.actif)} />
		<div class="niveaux" role="radiogroup" aria-label="Niveau pour {d.nom}">
			{#each niveaux as n (n)}
				<button
					class="niveau"
					name="niveau"
					value={n}
					role="radio"
					aria-checked={d.niveau === n}
					disabled={!d.actif}
				>
					{NIVEAUX_VEILLE[n].libelle}
				</button>
			{/each}
		</div>
	</form>
	<p class="niveau-expl">
		{d.actif ? NIVEAUX_VEILLE[d.niveau].expl : "Domaine désactivé : rien n'apparaît dans le flux."}
	</p>
</li>
