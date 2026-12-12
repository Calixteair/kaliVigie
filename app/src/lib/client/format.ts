// Dates relatives, pluriels et repérage des identifiants (CVE, numéros de texte) à passer en mono.

const fmtHeure = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' });
const fmtJour = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short' });

/** Âge lisible : « il y a 3 h », « hier, 18:40 », « 9 nov. ». */
export function age(iso: string, maintenant: number = Date.now()): string {
	const t = Date.parse(iso);
	if (!Number.isFinite(t)) return '';
	const min = Math.round((maintenant - t) / 60000);
	if (min < 1) return "à l'instant";
	if (min < 60) return `il y a ${min} min`;
	if (min < 24 * 60) return `il y a ${Math.round(min / 60)} h`;
	if (min < 48 * 60) return `hier, ${fmtHeure.format(t)}`;
	return fmtJour.format(t).replace('.', '');
}

export function dateCourte(iso: string): string {
	const t = Date.parse(iso);
	return Number.isFinite(t) ? fmtJour.format(t).replace('.', '') : 'date inconnue';
}

export function heure(iso: string): string {
	const t = Date.parse(iso);
	return Number.isFinite(t) ? fmtHeure.format(t) : '';
}

export function pluriel(n: number, un: string, plusieurs: string): string {
	return `${n} ${n > 1 ? plusieurs : un}`;
}

export interface Segment {
	texte: string;
	identifiant: boolean;
}

const ID_RE = /(CVE-\d{4}-\d{4,7}|\d{4}\/\d{1,4}\/UE|[0-9]{4}[A-Z]{1}[0-9]{4})/g;

/** Découpe un texte pour mettre les identifiants en police mono, sans passer par du HTML. */
export function segments(texte: string): Segment[] {
	return texte
		.split(ID_RE)
		.map((s, i) => ({ texte: s, identifiant: i % 2 === 1 }))
		.filter((s) => s.texte !== '');
}

/** Adresse sûre pour un lien externe : http(s) seulement. */
export function urlSure(url: string): string {
	return /^https?:\/\//i.test(url) ? url : '#';
}

/** Liste en français : « a, b et c », première lettre en capitale, point final. */
export function phraseDeRaisons(raisons: string[]): string {
	const liste = raisons.join(', ').replace(/, ([^,]*)$/, ' et $1');
	return liste ? `${liste.charAt(0).toUpperCase()}${liste.slice(1)}.` : '';
}
