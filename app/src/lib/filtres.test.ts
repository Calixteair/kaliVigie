import { describe, expect, it } from 'vitest';
import { filtresDepuisUrl, filtresNormalises, filtresVersUrl } from './filtres';
import type { Filtres } from './types';

const complet: Filtres = {
	domaines: ['cyber', 'ia'],
	fiabilite: ['verte', 'non_evaluee'],
	urgent: true,
	concerne: true,
	urgentOuConcerne: true,
	criticite: ['critique', 'faible'],
	periode: '7j',
	statut: ['lu', 'plus_tard'],
	sources: [12, 14],
	origines: ['OSINT'],
	aVerifier: true,
	couverture: true,
	q: 'faille été',
	tri: 'recent'
};

describe('filtres <-> URL', () => {
	it('aller-retour complet', () => {
		const url = filtresVersUrl(complet);
		expect(filtresDepuisUrl(new URLSearchParams(url))).toEqual(complet);
	});

	it('clés courtes du contrat', () => {
		const p = new URLSearchParams(filtresVersUrl(complet));
		expect(p.get('d')).toBe('cyber,ia');
		expect(p.get('src')).toBe('12,14');
		expect([p.get('u'), p.get('c'), p.get('uc'), p.get('v'), p.get('cv')]).toEqual(
			Array(5).fill('1')
		);
		expect(p.get('t')).toBe('recent');
	});

	it('filtres vides : chaîne vide, valeurs par défaut omises', () => {
		expect(filtresVersUrl({})).toBe('');
		expect(filtresVersUrl({ periode: 'tout', tri: 'importance' })).toBe('');
		expect(filtresDepuisUrl(new URLSearchParams())).toEqual({});
	});

	it('ignore les valeurs inconnues ou malformées', () => {
		const p = new URLSearchParams(
			'd=cyber,BAD!,&f=verte,bleue&u=0&cr=x&p=hier&st=inconnu&src=1,abc,-3,0&t=zzz&uc=true'
		);
		expect(filtresDepuisUrl(p)).toEqual({
			domaines: ['cyber'],
			fiabilite: ['verte'],
			sources: [1]
		});
	});

	it('borne la recherche et dédoublonne', () => {
		const f = filtresDepuisUrl(new URLSearchParams(`q=${'a'.repeat(500)}&d=ia,ia`));
		expect(f.q).toHaveLength(200);
		expect(f.domaines).toEqual(['ia']);
	});

	it("normalise un JSON venu de la base ou d'un formulaire", () => {
		expect(filtresNormalises({ domaines: ['ia'], urgent: true, inconnu: 1, tri: 'x' })).toEqual({
			domaines: ['ia'],
			urgent: true
		});
		expect(filtresNormalises(null)).toEqual({});
		expect(filtresNormalises([1])).toEqual({});
		expect(filtresNormalises('x')).toEqual({});
	});
});
