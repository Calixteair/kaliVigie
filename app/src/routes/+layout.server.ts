import type { LayoutServerLoad } from './$types';

/** Ce que l'interface sait de l'utilisateur : son nom et le droit de modifier l'inventaire. */
export const load: LayoutServerLoad = ({ locals }) => ({
	user: { nom: locals.user?.nom ?? '', admin: locals.user?.admin ?? false }
});
