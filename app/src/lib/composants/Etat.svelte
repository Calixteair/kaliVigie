<script lang="ts" module>
	export type CleEtat =
		| 'vide'
		| 'tout-trie'
		| 'aucun'
		| 'plus-tard-vide'
		| 'erreur'
		| 'premier'
		| 'introuvable'
		| 'refuse'
		| 'session'
		| 'requete'
		| 'serveur';

	const ERREURS: readonly CleEtat[] = [
		'erreur',
		'introuvable',
		'refuse',
		'session',
		'requete',
		'serveur'
	];
</script>

<script lang="ts">
	// États sans liste : vide, tout trié, aucun résultat, plus tard vide, erreur, premier lancement.
	import type { Snippet } from 'svelte';

	const TEXTES: Record<CleEtat, [string, string]> = {
		vide: [
			'Rien de nouveau depuis ce matin',
			'La veille se met à jour toutes les 10 minutes. Reviens plus tard, ou relis ce que tu as mis de côté.'
		],
		'tout-trie': [
			'Tout est trié',
			"Tu as fait le tour de tes domaines. Les prochains sujets apparaîtront ici dès qu'ils sont publiés."
		],
		aucun: [
			'Aucun sujet ne correspond',
			'Aucun sujet ne passe tous les filtres actifs. Retire-en un, ou efface-les tous.'
		],
		'plus-tard-vide': [
			'Rien de mis de côté',
			'Les sujets que tu marques « Plus tard » se retrouvent ici.'
		],
		erreur: [
			'Impossible de charger les sujets',
			'Le serveur ne répond pas. Vérifie ta connexion, puis réessaie.'
		],
		premier: [
			'Choisis tes domaines',
			'Active ceux que tu veux suivre, puis règle la quantité. Tu pourras tout changer plus tard.'
		],
		introuvable: [
			"Cette page n'existe pas.",
			"L'adresse est peut-être erronée, ou le sujet a été retiré."
		],
		refuse: ['Accès refusé.', "Ton compte n'a pas le droit d'ouvrir cette page."],
		session: ['Ta session a expiré.', 'Reconnecte-toi pour retrouver ta veille.'],
		requete: [
			'Requête invalide.',
			"L'adresse contient un réglage que l'application ne comprend pas."
		],
		serveur: [
			'Le serveur ne répond pas…',
			'Réessaie dans un instant. Les tris déjà enregistrés sont gardés.'
		]
	};

	let { cle, actions }: { cle: CleEtat; actions?: Snippet } = $props();
</script>

<section class="etat" role={ERREURS.includes(cle) ? 'alert' : 'status'}>
	<h2>{TEXTES[cle][0]}</h2>
	<p>{TEXTES[cle][1]}</p>
	{#if actions}<div class="etat-actions">{@render actions()}</div>{/if}
</section>
