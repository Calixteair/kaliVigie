// @vitest-environment jsdom
import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import Fiabilite from './Fiabilite.svelte';

describe('Fiabilite', () => {
	it.each([
		['verte', 'Fiable', 'ok'],
		['orange', 'À confirmer', 'warn'],
		['rouge', 'Fragile', 'bad'],
		[null, 'Non évaluée', 'nd']
	] as const)('%s : un libellé en toutes lettres et une forme propre', (valeur, libelle, forme) => {
		const { container } = render(Fiabilite, { valeur });
		expect(screen.getByText(libelle)).toBeTruthy();
		const svg = container.querySelector('svg');
		expect(svg?.getAttribute('aria-hidden')).toBe('true');
		expect(container.querySelector(forme === 'nd' ? '.nd-forme' : '.fiab-forme')).not.toBeNull();
		container.dataset.forme = forme;
	});

	it('donne une forme différente à chaque niveau (pas la couleur seule)', () => {
		const formes = (['verte', 'orange', 'rouge'] as const).map((valeur) => {
			const { container, unmount } = render(Fiabilite, { valeur });
			const d =
				container.querySelector('.fiab-forme')?.tagName +
				(container.querySelector('.fiab-forme')?.getAttribute('d') ?? '');
			unmount();
			return d;
		});
		expect(new Set(formes).size).toBe(3);
	});
});
