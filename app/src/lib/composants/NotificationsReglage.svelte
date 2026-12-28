<script lang="ts">
	// Notifications : deux interrupteurs, chacun dans son formulaire natif qui n'envoie que son propre champ
	// (mise à jour optimiste, annulée pour ce seul champ si le serveur refuse).
	import { applyAction, enhance, type SubmitFunction } from '$app/forms';
	import { messageErreur } from '#lib/client/erreurs';
	import { NOTIFICATIONS } from '#lib/client/libelles';
	import type { PreferencesNotifications } from '#lib/types';

	interface Props {
		preferences: PreferencesNotifications;
		/** Erreur renvoyée par le serveur sans JavaScript (rechargement de la page). */
		erreurServeur?: string | null;
	}
	let { preferences, erreurServeur = null }: Props = $props();

	// Valeurs affichées : celles du serveur, remplacées tout de suite par le choix de l'utilisateur.
	let digest = $derived(preferences.digestMail);
	let alertes = $derived(preferences.alertesUrgentes);
	let erreur = $state<string | null>(null);
	const message = $derived(erreur ?? erreurServeur);
	const sansEmail = $derived(!preferences.email);
	const sansCanal = $derived(sansEmail && !preferences.ntfy);

	const soumettre: SubmitFunction = ({ formData }) => {
		const champ = formData.get('champ');
		const valeur = formData.get('valeur') === 'true';
		const restaurer = champ === 'digest_mail' ? digest : alertes;
		const ecrire = (v: boolean) => (champ === 'digest_mail' ? (digest = v) : (alertes = v));
		ecrire(valeur);
		erreur = null;
		return async ({ result, update }) => {
			if (result.type === 'success') return update({ reset: false });
			if (result.type === 'redirect') return applyAction(result);
			ecrire(restaurer);
			erreur =
				result.type === 'failure'
					? (messageErreur(result.data) ?? NOTIFICATIONS.echec)
					: NOTIFICATIONS.echec;
		};
	};
</script>

<section class="notifications-reglage" aria-labelledby="h-notifications">
	<h2 id="h-notifications">{NOTIFICATIONS.titre}</h2>
	<p class="intro">
		{#if preferences.email}
			{NOTIFICATIONS.adresse} <strong class="notif-adresse">{preferences.email}</strong>
		{:else}
			{sansCanal ? NOTIFICATIONS.sansCanal : NOTIFICATIONS.sansEmail}
		{/if}
	</p>
	<ul>
		<li class="domaine-reglage">
			<form method="POST" action="?/notifications" class="dr-tete" use:enhance={soumettre}>
				<div>
					<p class="dr-nom" id="notif-digest">{NOTIFICATIONS.digest.nom}</p>
					<p class="dr-desc" id="notif-digest-aide">{NOTIFICATIONS.digest.aide}</p>
				</div>
				<input type="hidden" name="champ" value="digest_mail" />
				<button
					class="interrupteur"
					name="valeur"
					value={digest ? 'false' : 'true'}
					role="switch"
					aria-checked={digest}
					aria-labelledby="notif-digest"
					aria-describedby="notif-digest-aide"
					disabled={sansEmail}
				></button>
			</form>
		</li>
		<li class="domaine-reglage">
			<form method="POST" action="?/notifications" class="dr-tete" use:enhance={soumettre}>
				<div>
					<p class="dr-nom" id="notif-alertes">{NOTIFICATIONS.alertes.nom}</p>
					<p class="dr-desc" id="notif-alertes-aide">{NOTIFICATIONS.alertes.aide}</p>
				</div>
				<input type="hidden" name="champ" value="alertes_urgentes" />
				<button
					class="interrupteur"
					name="valeur"
					value={alertes ? 'false' : 'true'}
					role="switch"
					aria-checked={alertes}
					aria-labelledby="notif-alertes"
					aria-describedby="notif-alertes-aide"
					disabled={sansCanal}
				></button>
			</form>
		</li>
	</ul>
	<p class="erreur-form" role="alert">{message ?? ''}</p>
</section>
