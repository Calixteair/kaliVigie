// Avertissements du détail d'un sujet : relecture, contradictions, vérifications manquantes.
import type { SujetDetail } from '#lib/types';
import { pluriel } from './format';

export interface Avertissement {
	titre: string;
	corps: string;
}

export function avertissementsDe(s: SujetDetail): Avertissement[] {
	const sortie: Avertissement[] = [];
	const aResume = s.resume.length > 0;
	if (s.revendication)
		sortie.push({
			titre: 'Revendication non confirmée.',
			corps: "Un groupe annonce cette fuite ; aucune source indépendante ne l'a vérifiée."
		});
	if (s.relectureStatut === 'probleme' && s.avertissement)
		sortie.push({ titre: 'Relecture.', corps: `${s.avertissement.replace(/\.$/, '')}.` });
	if (s.relectureStatut === 'echec')
		sortie.push({ titre: 'Non relu.', corps: "La relecture automatique n'a pas abouti." });
	if (s.contradiction)
		sortie.push({
			titre: 'Sources contradictoires.',
			corps: 'Les sources ne disent pas la même chose sur ce sujet.'
		});
	if (aResume && !s.resumeVerifie)
		sortie.push({
			titre: 'Citations non vérifiées.',
			corps: "Certaines citations n'ont pas été retrouvées dans l'article cité."
		});
	if (aResume && !s.fideliteControlee)
		sortie.push({
			titre: 'Fidélité non contrôlée.',
			corps: "Le résumé n'a pas été comparé aux sources par un second contrôle."
		});
	if (aResume && s.phrasesRetirees > 0)
		sortie.push({
			titre: pluriel(s.phrasesRetirees, 'phrase retirée.', 'phrases retirées.'),
			corps: 'Leur citation était absente ou infidèle, elles ne figurent pas dans le résumé.'
		});
	return sortie;
}

/** Raisons de criticité à afficher : la revendication a déjà son avertissement. */
export const raisonsCriticite = (s: SujetDetail): string[] =>
	s.criticiteRaisons.filter((r) => !/revendication non confirmée/i.test(r));
