// @vitest-environment jsdom
import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import NotificationsReglage from './NotificationsReglage.svelte';

vi.mock('$app/forms', () => ({ enhance: () => ({ destroy() {} }), applyAction: vi.fn() }));

const prefs = { email: 'ada@exemple.fr', ntfy: false, digestMail: true, alertesUrgentes: false };

describe('NotificationsReglage', () => {
	it('affiche les deux interrupteurs avec leur état, leur aide et l’adresse', () => {
		render(NotificationsReglage, { preferences: prefs });
		const digest = screen.getByRole('switch', { name: 'Digest du matin par mail' });
		const alertes = screen.getByRole('switch', { name: 'Alertes urgentes' });
		expect(digest.getAttribute('aria-checked')).toBe('true');
		expect(alertes.getAttribute('aria-checked')).toBe('false');
		expect(digest.getAttribute('aria-describedby')).toBe('notif-digest-aide');
		expect(document.getElementById('notif-alertes-aide')?.textContent).toContain('au plus un');
		expect(screen.getByText('ada@exemple.fr')).toBeTruthy();
		expect((digest as HTMLButtonElement).disabled).toBe(false);
	});

	it('propose la valeur inverse à l’envoi', () => {
		render(NotificationsReglage, { preferences: prefs });
		expect(
			screen.getByRole('switch', { name: 'Digest du matin par mail' }).getAttribute('value')
		).toBe('false');
		expect(screen.getByRole('switch', { name: 'Alertes urgentes' }).getAttribute('value')).toBe(
			'true'
		);
	});

	const interrupteur = (nom: string) =>
		screen.getByRole('switch', { name: nom }) as HTMLButtonElement;

	it('envoie le champ concerné et la valeur inverse, sans l’autre réglage', () => {
		const { container } = render(NotificationsReglage, { preferences: prefs });
		const champs = [...container.querySelectorAll('input[name="champ"]')].map(
			(i) => (i as HTMLInputElement).value
		);
		expect(champs).toEqual(['digest_mail', 'alertes_urgentes']);
		expect(
			container.querySelector('input[name="alertes_urgentes"], input[name="digest_mail"]')
		).toBeNull();
	});

	it('sans email ni ntfy : les deux interrupteurs sont désactivés', () => {
		render(NotificationsReglage, { preferences: { ...prefs, email: null } });
		expect(interrupteur('Digest du matin par mail').disabled).toBe(true);
		expect(interrupteur('Alertes urgentes').disabled).toBe(true);
		expect(screen.getByText(/rien ne peut être envoyé/)).toBeTruthy();
	});

	it('sans email mais avec ntfy : seul le digest est désactivé', () => {
		render(NotificationsReglage, { preferences: { ...prefs, email: null, ntfy: true } });
		expect(interrupteur('Digest du matin par mail').disabled).toBe(true);
		expect(interrupteur('Alertes urgentes').disabled).toBe(false);
		expect(screen.getByText(/le digest ne peut pas être envoyé/)).toBeTruthy();
	});

	it('libellé des alertes neutre : ni « mail » dans le nom, canal expliqué dans l’aide', () => {
		render(NotificationsReglage, { preferences: prefs });
		expect(interrupteur('Alertes urgentes').getAttribute('aria-describedby')).toBe(
			'notif-alertes-aide'
		);
		const aide = document.getElementById('notif-alertes-aide')?.textContent ?? '';
		expect(aide).toContain('ntfy');
		expect(aide).toContain('une fois par heure');
		expect(screen.queryByText('Alertes urgentes par mail')).toBeNull();
	});

	it('affiche l’erreur renvoyée par le serveur sans JavaScript', () => {
		render(NotificationsReglage, { preferences: prefs, erreurServeur: 'Valeur invalide : champ.' });
		expect(screen.getByRole('alert').textContent).toBe('Valeur invalide : champ.');
	});
});
