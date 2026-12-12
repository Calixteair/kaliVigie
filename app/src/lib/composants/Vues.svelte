<script lang="ts">
	import { resolve } from '$app/paths';
	// Vues enregistrées : appliquer, enregistrer la vue en cours, renommer, supprimer. Formulaires natifs.
	import { enhance } from '$app/forms';
	import { lienAction, lienFlux } from '#lib/client/filtres-ui';
	import { filtresVersUrl } from '#lib/filtres';
	import type { Filtres, Vue } from '#lib/types';
	import Icone from './Icone.svelte';

	interface Props {
		vues: Vue[];
		filtres: Filtres;
		recherche: string;
	}
	let { vues, filtres, recherche }: Props = $props();
	// Le composant existe deux fois (barre latérale et menu Vues) : un id par instance
	const idNom = $props.id();

	const courante = $derived(filtresVersUrl(filtres));
	const nomParDefaut = $derived(`Vue ${vues.length + 1}`);
</script>

<ul class="vues-liste">
	{#each vues as v (v.id)}
		<li class="vue">
			<a
				class="lat-item"
				href={resolve(lienFlux(v.filtres))}
				aria-current={filtresVersUrl(v.filtres) === courante ? 'true' : undefined}
			>
				<span class="vue-lib">{v.nom}</span>
				<span class="lat-fin"><span class="nb">{v.compte}</span></span>
			</a>
			<span class="vue-actions">
				<details class="vue-renommer">
					<summary class="bouton-icone" aria-label="Renommer la vue {v.nom}" title="Renommer">
						<Icone nom="crayon" petite />
					</summary>
					<form method="POST" action={lienAction(recherche, 'vueRenommer')} use:enhance>
						<input type="hidden" name="id" value={v.id} />
						<input
							class="vue-nom"
							name="nom"
							value={v.nom}
							maxlength="40"
							required
							aria-label="Nouveau nom de la vue {v.nom}"
						/>
					</form>
				</details>
				<form method="POST" action={lienAction(recherche, 'vueSupprimer')} use:enhance>
					<input type="hidden" name="id" value={v.id} />
					<button class="bouton-icone" aria-label="Supprimer la vue {v.nom}" title="Supprimer">
						<Icone nom="corbeille" petite />
					</button>
				</form>
			</span>
		</li>
	{:else}
		<li class="vue-aucune">Aucune vue enregistrée.</li>
	{/each}
</ul>
<form
	class="vue-nouvelle"
	method="POST"
	action={lienAction(recherche, 'vueEnregistrer')}
	use:enhance
>
	<input type="hidden" name="filtres" value={JSON.stringify(filtres)} />
	<label class="sr" for="{idNom}-nom">Nom de la nouvelle vue</label>
	<input id="{idNom}-nom" class="vue-nom" name="nom" value={nomParDefaut} maxlength="40" required />
	<button class="lat-item lat-ajout"><Icone nom="plus" petite />Enregistrer la vue en cours</button>
</form>
