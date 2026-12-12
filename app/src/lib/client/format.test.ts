import { describe, expect, it } from 'vitest';
import { commandeDeTouche } from './clavier';
import { segments, phraseDeRaisons, pluriel } from './format';
import { basculerValeur, lienAction, lienFlux, puces } from './filtres-ui';

const cible = { saisie: false, interactif: false, dansDetail: false };
const touche = (key: string) => ({ key, ctrlKey: false, metaKey: false, altKey: false });

describe('format', () => {
	it('isole les identifiants CVE', () => {
		expect(segments('Faille CVE-2026-1234 grave')).toEqual([
			{ texte: 'Faille ', identifiant: false },
			{ texte: 'CVE-2026-1234', identifiant: true },
			{ texte: ' grave', identifiant: false }
		]);
	});
	it('met en forme les raisons et les pluriels', () => {
		expect(phraseDeRaisons(['a', 'b', 'c'])).toBe('A, b et c.');
		expect(pluriel(2, 'source', 'sources')).toBe('2 sources');
	});
});

describe('clavier', () => {
	it('traduit les touches du flux', () => {
		const ctx = { cible, surcoucheOuverte: false };
		expect(commandeDeTouche(touche('j'), ctx)).toEqual({ type: 'suivant' });
		expect(commandeDeTouche(touche('l'), ctx)).toEqual({ type: 'decider', action: 'lu' });
		expect(commandeDeTouche(touche('3'), ctx)).toEqual({ type: 'domaine', rang: 3 });
		expect(commandeDeTouche(touche('/'), ctx)).toEqual({ type: 'recherche' });
	});
	it('ignore les touches dans un champ de saisie', () => {
		const ctx = { cible: { ...cible, saisie: true }, surcoucheOuverte: false };
		expect(commandeDeTouche(touche('l'), ctx)).toBeNull();
	});
});

describe('filtres-ui', () => {
	it('bascule une valeur et construit les liens', () => {
		const f = basculerValeur({}, 'fiabilite', 'verte');
		expect(lienFlux(f, 12)).toBe('/?f=verte&s=12');
		expect(basculerValeur(f, 'fiabilite', 'verte')).toEqual({});
		expect(lienAction('?d=ia', 'trier')).toBe('?d=ia&/trier');
		expect(lienAction('', 'trier')).toBe('?/trier');
	});
	it('produit une puce par filtre actif', () => {
		const p = puces({ fiabilite: ['verte'], urgent: true }, {}, []);
		expect(p.map((x) => x.libelle)).toEqual(['Fiable', 'Urgent seulement']);
	});
});
