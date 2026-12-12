import { describe, expect, it } from 'vitest';
import { lienAction, puces, requetePropre } from './filtres-ui';

describe('requetePropre', () => {
	it('garde les filtres et le sujet ouvert', () => {
		expect(requetePropre('?d=cyber&s=12')).toBe('d=cyber&s=12');
	});

	it("retire toute clé qui commence par « / » (nom d'action détourné)", () => {
		expect(requetePropre('?d=cyber&/inventaireRetirer&/trier=1')).toBe('d=cyber');
		expect(requetePropre('?%2Ftrier&u=1')).toBe('u=1');
	});

	it('retire le repère annulable', () => {
		expect(requetePropre('?annulable=7&f=verte')).toBe('f=verte');
	});

	it('accepte une requête vide', () => {
		expect(requetePropre('')).toBe('');
		expect(requetePropre('?')).toBe('');
	});
});

describe('lienAction', () => {
	it("vise l'action sans requête", () => {
		expect(lienAction('', 'trier')).toBe('?/trier');
		expect(lienAction('?', 'trier')).toBe('?/trier');
	});

	it('conserve le contexte de la page', () => {
		expect(lienAction('?d=cyber&s=3', 'annuler')).toBe('?d=cyber&s=3&/annuler');
	});

	it("n'obéit jamais à une action venue de l'adresse", () => {
		const lien = lienAction('?/vueSupprimer&d=ia', 'trier');
		expect(lien).toBe('?d=ia&/trier');
		expect(lien.match(/\/[a-zA-Z]+/g)).toEqual(['/trier']);
	});
});

describe('puces', () => {
	it("n'affiche plus de puce « Recherche » : `q` n'est pas un filtre du flux", () => {
		const liste = puces({ q: 'faille', urgent: true }, {}, []);
		expect(liste.map((p) => p.libelle)).toEqual(['Urgent seulement']);
	});
});
