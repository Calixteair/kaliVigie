// @vitest-environment jsdom
import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import type { SujetLigne } from '#lib/types';
import LigneSujet from './LigneSujet.svelte';

const base: SujetLigne = {
	id: 1,
	titre: 'Faille dans un serveur web',
	domaines: ['cyber'],
	fiabilite: 'verte',
	fiabiliteRaisons: [],
	importance: 0.8,
	nbSources: 3,
	extrait: 'Un correctif est disponible.',
	source: null,
	aResume: true,
	nouveau: null,
	depuisVisite: false,
	urgent: false,
	concerne: false,
	criticite: null,
	avertissement: null,
	aVerifier: false,
	revendication: false,
	statut: 'a_trier',
	derniereActivite: '2026-12-10T08:00:00Z'
};

function afficher(sujet: Partial<SujetLigne> = {}, marqueUrgent = true) {
	return render(LigneSujet, {
		sujet: { ...base, ...sujet },
		selectionnee: false,
		noms: { cyber: 'Cybersécurité' },
		maintenant: Date.parse('2026-12-10T10:00:00Z'),
		dansPlusTard: false,
		marqueUrgent,
		recherche: '',
		href: '/' as const,
		surOuvrir: vi.fn(),
		surDecision: vi.fn()
	});
}

describe('LigneSujet', () => {
	it('affiche titre, fiabilité en toutes lettres, domaine et sources', () => {
		afficher();
		expect(screen.getByRole('link', { name: /Faille dans un serveur web/ })).toBeTruthy();
		expect(screen.getByText('Fiable')).toBeTruthy();
		expect(screen.getByText(/Cybersécurité/)).toBeTruthy();
	});

	it('sans nouveauté : ni point ni ligne « Nouveau »', () => {
		const { container } = afficher();
		expect(container.querySelector('.point-nouveau')).toBeNull();
		expect(container.querySelector('.nouveau-txt')).toBeNull();
	});

	it('nouveau depuis la visite : point ocre et ligne « Nouveau : … »', () => {
		const { container } = afficher({
			depuisVisite: true,
			nouveau: { date: '2026-12-10T09:00:00Z', description: 'Un correctif est publié' }
		});
		expect(container.querySelector('.point-nouveau')).not.toBeNull();
		expect(container.querySelector('.nouveau-txt')?.textContent).toContain(
			'Nouveau : Un correctif est publié'
		);
		expect(container.querySelector('.ligne')?.classList.contains('deja-vu')).toBe(false);
	});

	it('nouveauté déjà vue : la ligne reste, sans point', () => {
		const { container } = afficher({
			depuisVisite: false,
			nouveau: { date: '2026-12-09T09:00:00Z', description: 'Une victime de plus' }
		});
		expect(container.querySelector('.point-nouveau')).toBeNull();
		expect(container.querySelector('.nouveau-txt')).not.toBeNull();
		expect(container.querySelector('.ligne')?.classList.contains('deja-vu')).toBe(true);
	});

	it('urgent et te concerne portent un libellé', () => {
		afficher({ urgent: true, concerne: true });
		expect(screen.getByText('Urgent')).toBeTruthy();
		expect(screen.getByText('Te concerne')).toBeTruthy();
	});

	it("n'affiche « Urgent » que si le tri ne regroupe pas déjà les urgents", () => {
		afficher({ urgent: true }, false);
		expect(screen.queryByText('Urgent')).toBeNull();
	});
});
