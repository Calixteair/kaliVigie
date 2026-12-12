<script lang="ts">
	// Déconnexion : un formulaire POST natif vers /auth/logout, qui marche sans JavaScript.
	let { classe = 'bouton' }: { classe?: string } = $props();
</script>

<form method="POST" action="/auth/logout">
	<button class={classe}>Se déconnecter</button>
</form>
