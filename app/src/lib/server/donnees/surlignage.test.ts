import { describe, expect, it } from 'vitest';
import { debutEchappe, surligner, termesDe } from './surlignage';

describe('termesDe', () => {
	it('retire accents, casse et ponctuation', () => {
		expect(termesDe('Été, FAILLE (CVE-2024)')).toEqual(['ete', 'faille', 'cve', '2024']);
	});
	it('borne le nombre de termes', () => {
		expect(termesDe('a b c d e f g h i j')).toHaveLength(8);
	});
});

describe('surligner', () => {
	it("surligne sans tenir compte des accents et garde le texte d'origine", () => {
		expect(surligner('Une faille cet été', termesDe('ete'))).toBe(
			'Une faille cet <mark>été</mark>'
		);
	});
	it('prefixe : le mot entier est surligné', () => {
		expect(surligner('vulnérabilités critiques', termesDe('vulner'))).toBe(
			'<mark>vulnérabilités</mark> critiques'
		);
	});
	it('échappe tout sauf <mark>', () => {
		const html = surligner('<script>alert(1)</script> faille & "x"', termesDe('faille'));
		expect(html).toBe(
			'&lt;script&gt;alert(1)&lt;/script&gt; <mark>faille</mark> &amp; &quot;x&quot;'
		);
	});
	it('un terme qui ressemble à du HTML ne produit pas de balise', () => {
		expect(termesDe('<b>')).toEqual(['b']);
		expect(surligner('a <b>gras</b>', termesDe('<b>'))).toBe(
			'a &lt;<mark>b</mark>&gt;gras&lt;/<mark>b</mark>&gt;'
		);
	});
	it('null sans occurrence', () => {
		expect(surligner('rien', termesDe('faille'))).toBeNull();
	});
	it('fenêtre autour de la première occurrence', () => {
		const html =
			surligner(`${'x '.repeat(200)}faille ${'y '.repeat(200)}`, termesDe('faille')) ?? '';
		expect(html.startsWith('…')).toBe(true);
		expect(html.endsWith('…')).toBe(true);
		expect(html).toContain('<mark>faille</mark>');
	});
});

describe('debutEchappe', () => {
	it('échappe et tronque', () => {
		expect(debutEchappe('<i>' + 'a'.repeat(300))).toMatch(/^&lt;i&gt;a+…$/);
	});
});
