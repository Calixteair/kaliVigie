// Surlignage des termes cherchés : tout le texte est échappé, seule la balise <mark> est ajoutée.

const MAX_TERMES = 8;
const MAX_TERME = 50;
const FENETRE = 200;
const AVANT = 60;
const ECHAPPEMENTS: Record<string, string> = {
	'&': '&amp;',
	'<': '&lt;',
	'>': '&gt;',
	'"': '&quot;',
	"'": '&#39;'
};

export function echapper(texte: string): string {
	return texte.replace(/[&<>"']/g, (c) => ECHAPPEMENTS[c]);
}

/** Minuscules sans accents, un caractère par caractère d'origine (les positions restent alignées). */
function normaliserCaractere(c: string): string {
	const base = c.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
	return base.length === 1 ? base : c.length === 1 ? c.toLowerCase() : '�';
}

export function normaliser(texte: string): string {
	return [...texte].map(normaliserCaractere).join('');
}

/** Mots de la requête : lettres et chiffres, sans accents ni majuscules, doublons retirés. */
export function termesDe(q: string): string[] {
	const mots = normaliser(q).match(/[\p{L}\p{N}]+/gu) ?? [];
	return [...new Set(mots.map((m) => m.slice(0, MAX_TERME)))].slice(0, MAX_TERMES);
}

type Plage = [debut: number, fin: number];

function plagesDe(normalise: string[], termes: string[]): Plage[] {
	const motif = new RegExp(`(?<![\\p{L}\\p{N}])(?:${termes.join('|')})[\\p{L}\\p{N}]*`, 'gu');
	return [...normalise.join('').matchAll(motif)].map((m) => [m.index, m.index + m[0].length]);
}

function rendre(caracteres: string[], plages: Plage[], debut: number, fin: number): string {
	let html = '';
	let curseur = debut;
	for (const [d, f] of plages.filter(([d, f]) => d < fin && f > debut)) {
		const dd = Math.max(d, debut);
		const ff = Math.min(f, fin);
		html += echapper(caracteres.slice(curseur, dd).join(''));
		html += `<mark>${echapper(caracteres.slice(dd, ff).join(''))}</mark>`;
		curseur = ff;
	}
	return html + echapper(caracteres.slice(curseur, fin).join(''));
}

/** Fragment du texte autour de la première occurrence, surligné ; null si aucun terme n'y figure. */
export function surligner(texte: string, termes: string[]): string | null {
	if (!termes.length) return null;
	const caracteres = [...texte.replace(/\s+/g, ' ').trim()];
	const plages = plagesDe(caracteres.map(normaliserCaractere), termes);
	if (!plages.length) return null;
	const debut = Math.max(0, plages[0][0] - AVANT);
	const fin = Math.min(caracteres.length, debut + FENETRE);
	const corps = rendre(caracteres, plages, debut, fin);
	return `${debut > 0 ? '…' : ''}${corps}${fin < caracteres.length ? '…' : ''}`;
}

/** Début du texte, échappé, quand aucun fragment ne correspond. */
export function debutEchappe(texte: string): string {
	const propre = texte.replace(/\s+/g, ' ').trim();
	return echapper(propre.slice(0, FENETRE)) + (propre.length > FENETRE ? '…' : '');
}
