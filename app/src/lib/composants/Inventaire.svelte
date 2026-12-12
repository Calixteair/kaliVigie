<script lang="ts">
	// Inventaire global : les produits qui font dire « te concerne ». Mêmes limites que le CLI du worker.
	import { enhance, type SubmitFunction } from '$app/forms';
	import Icone from './Icone.svelte';
	import type { ProduitInventaire } from '#lib/types';

	interface Props {
		inventaire: ProduitInventaire[];
		erreur: string | null;
		/** Seul un administrateur modifie l'inventaire (le serveur répond 403 aux autres). */
		admin: boolean;
	}
	let { inventaire, erreur, admin }: Props = $props();

	let refus = $state<string | null>(null);
	const message = $derived(refus ?? erreur);

	// Une erreur 403 s'affiche ici, dans la section, au lieu de remplacer toute la page.
	const soumettre: SubmitFunction = () => {
		refus = null;
		return async ({ result, update }) => {
			if (result.type === 'error' && result.status === 403)
				refus = "Accès refusé : seul un administrateur peut modifier l'inventaire.";
			else await update();
		};
	};
</script>

<section class="inventaire" aria-labelledby="h-inventaire">
	<h2 id="h-inventaire">Ton inventaire</h2>
	<p class="intro">
		Les produits, services ou organisations que tu utilises. Un sujet qui les cite est marqué « Te
		concerne ».
	</p>
	{#if !admin}
		<p class="lecture-seule">Seul un administrateur peut modifier l'inventaire.</p>
	{/if}
	<ul class="inv-liste">
		{#each inventaire as p (p.id)}
			<li class="inv-ligne">
				<div>
					<p class="dr-nom">{p.produit}</p>
					{#if p.alias.length}<p class="dr-desc">Aussi : {p.alias.join(', ')}</p>{/if}
				</div>
				{#if admin}
					<form method="POST" action="?/inventaireRetirer" use:enhance={soumettre}>
						<input type="hidden" name="id" value={p.id} />
						<button
							class="bouton-icone"
							aria-label="Retirer {p.produit} de l'inventaire"
							title="Retirer"
						>
							<Icone nom="corbeille" />
						</button>
					</form>
				{/if}
			</li>
		{:else}
			<li class="vue-aucune">Aucun produit pour l'instant.</li>
		{/each}
	</ul>
	{#if admin}
		<form class="inv-ajout" method="POST" action="?/inventaireAjouter" use:enhance={soumettre}>
			<label>
				<span>Produit</span>
				<input name="produit" required minlength="3" maxlength="100" autocomplete="off" />
			</label>
			<label>
				<span>Alias (séparés par des virgules, 3 caractères minimum chacun)</span>
				<input name="alias" maxlength="300" autocomplete="off" />
			</label>
			<button class="bouton principal"><Icone nom="plus" petite />Ajouter</button>
		</form>
	{/if}
	{#if message}<p class="erreur-form" role="alert">{message}</p>{/if}
</section>
