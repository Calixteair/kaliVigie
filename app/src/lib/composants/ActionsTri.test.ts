// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { annulation } from '#lib/client/annuler.svelte';
import ActionsTri from './ActionsTri.svelte';
import Toast from './Toast.svelte';

afterEach(() => annulation.effacer());

describe('ActionsTri', () => {
	it('envoie la décision choisie pour le bon sujet', async () => {
		const surDecision = vi.fn();
		render(ActionsTri, {
			sujet: 42,
			recherche: '',
			dansPlusTard: false,
			variante: 'detail',
			surDecision
		});
		await fireEvent.click(screen.getByRole('button', { name: /Plus tard/ }));
		expect(surDecision).toHaveBeenCalledWith(42, 'plus_tard');
	});

	it('vise une action propre, sans reprendre une clé « / » de la page', () => {
		const { container } = render(ActionsTri, {
			sujet: 1,
			recherche: '?d=ia&/vueSupprimer',
			dansPlusTard: false,
			variante: 'ligne',
			surDecision: vi.fn()
		});
		expect(container.querySelector('form')?.getAttribute('action')).toBe('?d=ia&/trier');
	});

	it('dans « Plus tard », la même touche remet à trier', () => {
		render(ActionsTri, {
			sujet: 1,
			recherche: '',
			dansPlusTard: true,
			variante: 'ligne',
			surDecision: vi.fn()
		});
		expect(screen.getByRole('button', { name: 'Remettre à trier' })).toBeTruthy();
	});
});

describe("Toast d'annulation", () => {
	it('propose « Annuler » après un tri et appelle le rappel avec le sujet', async () => {
		const surAnnuler = vi.fn();
		render(Toast, { surAnnuler });
		annulation.afficher('Marqué comme lu.', 7);
		const bouton = await screen.findByRole('button', { name: /Annuler/ });
		await fireEvent.click(bouton);
		expect(surAnnuler).toHaveBeenCalledWith(7);
	});

	it("n'offre pas d'annulation pour un simple message d'erreur", async () => {
		render(Toast, { surAnnuler: vi.fn() });
		annulation.afficher("L'action a échoué.", null);
		expect(await screen.findByText("L'action a échoué.")).toBeTruthy();
		expect(screen.queryByRole('button', { name: /Annuler/ })).toBeNull();
	});
});
