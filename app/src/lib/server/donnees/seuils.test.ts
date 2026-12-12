import { describe, expect, it } from 'vitest';
import { lireSeuils } from './seuils';

describe('lireSeuils', () => {
	it('défauts 0,4 et 0,7', () => {
		expect(lireSeuils({})).toEqual({ important: 0.4, majeur: 0.7 });
	});
	it('lit les variables', () => {
		expect(lireSeuils({ SEUIL_IMPORTANT: '0.5', SEUIL_MAJEUR: '0.9' })).toEqual({
			important: 0.5,
			majeur: 0.9
		});
	});
	it('valeur invalide ou hors bornes : défaut', () => {
		expect(lireSeuils({ SEUIL_IMPORTANT: 'abc', SEUIL_MAJEUR: '3' })).toEqual({
			important: 0.4,
			majeur: 0.7
		});
	});
});
