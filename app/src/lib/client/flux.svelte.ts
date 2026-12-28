// Sélection, détail et décisions de tri du flux : tout ce qui se passe sans recharger la page.
import { replaceState } from '$app/navigation';
import { untrack } from 'svelte';
import { SvelteMap, SvelteURL } from 'svelte/reactivity';
import type { ActionTri, SujetDetail, SujetLigne } from '#lib/types';
import { annulation, MESSAGES_TRI } from './annuler.svelte';
import { annulerSujet, trierSujet } from './trier';

/** Pause avant de charger le détail pendant une navigation (touche maintenue, clics en série). */
export const ATTENTE_NAVIGATION_MS = 250;
/** Un détail plus récent que ça est réaffiché sans redemander le serveur. */
export const FRAICHEUR_CACHE_MS = 60_000;

interface EntreeCache {
	detail: SujetDetail;
	le: number;
}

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
	#cache = new SvelteMap<number, EntreeCache>();
	#demande = 0;
	#attente: ReturnType<typeof setTimeout> | undefined;
	#enCours: AbortController | undefined;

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
				this.#cache.set(detail.id, { detail, le: Date.now() });
				this.detail = detail;
				this.sel = detail.id;
				this.detailOuvert = true;
				return;
			}
			this.detailOuvert = false;
			if (this.sel === null || !this.sujets.some((s) => s.id === this.sel))
				this.sel = this.sujets[0]?.id ?? null;
			// Différé : un tri recharge les données de la page, une série de tris rapides ne doit pas
			// déclencher un appel par sujet.
			if (this.#large() && this.sel !== null) this.#charger(this.sel, true);
			else this.detail = null;
		});
	}

	get position(): string {
		const i = this.sujets.findIndex((s) => s.id === this.sel);
		return i >= 0 ? `${i + 1} sur ${this.sujets.length}` : '';
	}

	/**
	 * Affiche le détail de `id`. Le cache récent évite tout appel ; sinon l'appel part après
	 * `ATTENTE_NAVIGATION_MS` si `differer` (navigation), et une demande remplacée est annulée.
	 * Sans ces deux garde-fous, parcourir le flux au clavier envoyait une requête par sujet survolé,
	 * assez pour que CrowdSec bannisse l'IP comme un robot (http-crawl-non_statics).
	 */
	#charger(id: number, differer = false): void {
		const demande = ++this.#demande;
		clearTimeout(this.#attente);
		this.#enCours?.abort();
		this.erreurDetail = false;
		const connu = this.#cache.get(id);
		if (connu) this.detail = connu.detail;
		if (connu && Date.now() - connu.le < FRAICHEUR_CACHE_MS) return;
		const lancer = () => void this.#telecharger(id, demande);
		if (differer) this.#attente = setTimeout(lancer, ATTENTE_NAVIGATION_MS);
		else lancer();
	}

	async #telecharger(id: number, demande: number): Promise<void> {
		const controle = new AbortController();
		this.#enCours = controle;
		try {
			const rep = await fetch(`/api/sujets/${id}`, {
				headers: { accept: 'application/json' },
				signal: controle.signal
			});
			if (!rep.ok) throw new Error('detail');
			const d = (await rep.json()) as SujetDetail;
			this.#cache.set(id, { detail: d, le: Date.now() });
			if (demande === this.#demande) this.detail = d;
		} catch {
			if (demande === this.#demande && !controle.signal.aborted) this.erreurDetail = true;
		} finally {
			if (this.#enCours === controle) this.#enCours = undefined;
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

	/**
	 * Sélectionne un sujet ; le détail suit sur grand écran, ou s'ouvre si `ouvrir`.
	 * `navigation` : sélection de passage (clavier), le chargement attend une pause.
	 */
	choisir(id: number | null, ouvrir = false, navigation = false): void {
		this.sel = id;
		if (id === null) {
			this.detailOuvert = false;
			this.detail = null;
			this.#url(null);
			return;
		}
		if (ouvrir) this.detailOuvert = true;
		if (ouvrir || this.#large()) {
			this.#charger(id, navigation);
			this.#url(id);
		}
	}

	deplacer(delta: number): void {
		const liste = this.sujets;
		if (!liste.length) return;
		const i = liste.findIndex((s) => s.id === this.sel);
		const cible = liste[Math.min(liste.length - 1, Math.max(0, (i < 0 ? -1 : i) + delta))];
		this.choisir(cible.id, this.detailOuvert, true);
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
		if (etaitSelection)
			this.choisir(suivant?.id ?? null, this.detailOuvert && suivant !== null, true);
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
