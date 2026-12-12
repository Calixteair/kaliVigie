<script lang="ts" module>
	// Icônes au trait, décoratives : le sens est toujours porté par un libellé voisin.
	const TRACES = {
		check: 'M5 12.5l4.5 4.5L19 7.5',
		horloge: 'M12 7.5V12l3 2M20.5 12a8.5 8.5 0 11-17 0 8.5 8.5 0 0117 0z',
		masquer: 'M8 12h8M20.5 12a8.5 8.5 0 11-17 0 8.5 8.5 0 0117 0z',
		fermer: 'M6 6l12 12M18 6L6 18',
		chevron: 'M9.5 6l6 6-6 6',
		haut: 'M6 14.5l6-6 6 6',
		bas: 'M6 9.5l6 6 6-6',
		externe: 'M14 5h5v5M19 5l-8 8M18 14v4a1 1 0 01-1 1H6a1 1 0 01-1-1V7a1 1 0 011-1h4',
		info: 'M12 11v5M12 8v.01M20.5 12a8.5 8.5 0 11-17 0 8.5 8.5 0 0117 0z',
		loupe: 'M16 16l4.5 4.5M17.5 11a6.5 6.5 0 11-13 0 6.5 6.5 0 0113 0z',
		filtres:
			'M4 7h10M18 7h2M4 17h2M10 17h10M18 7a2 2 0 11-4 0 2 2 0 014 0zM10 17a2 2 0 11-4 0 2 2 0 014 0z',
		vues: 'M7 4h10a1 1 0 011 1v15l-6-4-6 4V5a1 1 0 011-1z',
		crayon: 'M5 19l1-4L16.5 4.5l3 3L9 18z',
		corbeille: 'M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12',
		plus: 'M12 5v14M5 12h14',
		drapeau: 'M6 20V4M6 5h11l-2.5 4L17 13H6'
	} as const;

	export type NomIcone = keyof typeof TRACES;
</script>

<script lang="ts">
	let {
		nom,
		petite = false,
		classe = ''
	}: { nom: NomIcone; petite?: boolean; classe?: string } = $props();
</script>

<svg class="icone {petite ? 'icone-s' : ''} {classe}" viewBox="0 0 24 24" aria-hidden="true">
	<path d={TRACES[nom]} />
</svg>
