// Sélection, détail et décisions de tri du flux : tout ce qui se passe sans recharger la page.
import { replaceState } from '$app/navigation';
import { untrack } from 'svelte';
import { SvelteMap, SvelteURL } from 'svelte/reactivity';
import type { ActionTri, SujetDetail, SujetLigne } from '#lib/types';
import { annulation, MESSAGES_TRI } from './annuler.svelte';
import { annulerSujet, trierSujet } from './trier';

export interface DonneesFlux {
	sujets: SujetLigne[];
	detail: SujetDetail | null;
}

export class ControleurFlux {
	sel = $state<number | null>(null);
	detail = $state<SujetDetail | null>(null);
	detailOuvert = $state(false);
	erreurDetail = $state(false);
	masques = $state<number[]>([]);
	annonce = $state('');

	#lire: () => DonneesFlux;
	#large: () => boolean;
	#cache = new SvelteMap<number, SujetDetail>();
	#demande = 0;

	get sujets(): SujetLigne[] {
		return this.#lire().sujets.filter((s) => !this.masques.includes(s.id));
	}

	constructor(lire: () => DonneesFlux, large: () => boolean) {
		this.#lire = lire;
		this.#large = large;
	}

	/** À appeler quand les données serveur changent (navigation, rechargement après un tri). */
	synchroniser(): void {
		const { detail } = this.#lire();
		untrack(() => {
			this.masques = [];
			if (detail) {
				this.#cache.set(detail.id, detail);
				this.detail = detail;
				this.sel = detail.id;
				this.detailOuvert = true;
				return;
			}
			this.detailOuvert = false;
			if (this.sel === null || !this.sujets.some((s) => s.id === this.sel))
				this.sel = this.sujets[0]?.id ?? null;
			if (this.#large() && this.sel !== null) void this.#charger(this.sel);
			else this.detail = null;
		});
	}

	get position(): string {
		const i = this.sujets.findIndex((s) => s.id === this.sel);
		return i >= 0 ? `${i + 1} sur ${this.sujets.length}` : '';
	}

	async #charger(id: number): Promise<void> {
		const demande = ++this.#demande;
		this.erreurDetail = false;
		const connu = this.#cache.get(id);
		if (connu) this.detail = connu;
		try {
			const rep = await fetch(`/api/sujets/${id}`, { headers: { accept: 'application/json' } });
			if (!rep.ok) throw new Error('detail');
			const d = (await rep.json()) as SujetDetail;
			this.#cache.set(id, d);
			if (demande === this.#demande) this.detail = d;
		} catch {
			if (demande === this.#demande) this.erreurDetail = true;
		}
	}

	#url(id: number | null): void {
		const url = new SvelteURL(location.href);
		if (id === null) url.searchParams.delete('s');
		else url.searchParams.set('s', String(id));
		// Même page, seul `?s=` change : pas de navigation à résoudre.
		// eslint-disable-next-line svelte/no-navigation-without-resolve
		replaceState(url, {});
	}

	/** Sélectionne un sujet ; le détail suit sur grand écran, ou s'ouvre si `ouvrir`. */
	choisir(id: number | null, ouvrir = false): void {
		this.sel = id;
		if (id === null) {
			this.detailOuvert = false;
			this.detail = null;
			this.#url(null);
			return;
		}
		if (ouvrir) this.detailOuvert = true;
		if (ouvrir || this.#large()) {
			void this.#charger(id);
			this.#url(id);
		}
	}

	deplacer(delta: number): void {
		const liste = this.sujets;
		if (!liste.length) return;
		const i = liste.findIndex((s) => s.id === this.sel);
		const cible = liste[Math.min(liste.length - 1, Math.max(0, (i < 0 ? -1 : i) + delta))];
		this.choisir(cible.id, this.detailOuvert);
	}

	fermer(): void {
		if (!this.detailOuvert) return;
		this.detailOuvert = false;
		if (!this.#large()) this.#url(null);
	}

	async decider(id: number, action: ActionTri, dansPlusTard: boolean): Promise<void> {
		const liste = this.sujets;
		const i = liste.findIndex((s) => s.id === id);
		const suivant = liste[i + 1] ?? liste[i - 1] ?? null;
		const cle = dansPlusTard && action === 'plus_tard' ? 'retour' : action;
		this.masques = [...this.masques, id];
		const etaitSelection = id === this.sel || this.detail?.id === id;
		if (etaitSelection) this.choisir(suivant?.id ?? null, this.detailOuvert && suivant !== null);
		const resultat = await trierSujet(id, action);
		if (resultat.ok) {
			annulation.afficher(MESSAGES_TRI[cle], id);
			this.annonce = MESSAGES_TRI[cle];
		} else {
			this.masques = this.masques.filter((m) => m !== id);
			annulation.afficher(resultat.message, null);
			this.annonce = resultat.message;
		}
	}

	async annuler(id: number): Promise<void> {
		annulation.effacer();
		const resultat = await annulerSujet(id);
		this.annonce = resultat.ok ? 'Décision annulée.' : resultat.message;
		if (resultat.ok) this.choisir(id, this.detailOuvert);
	}
}
