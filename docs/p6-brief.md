# P6 — brief de design (validé le 2026-12-11)

Contexte : `PRODUCT.md`, `DESIGN.md` (seed « La lampe de la vigie »).

1. **Résumé** : PWA en trois écrans (flux de sujets, détail d'un sujet, réglages des domaines), pour l'auteur, puis son père et des amis. Trier vite le matin, lire en confiance le soir.
2. **Action principale** : parcourir les sujets nouveaux, juger (titre, fiabilité, résumé), décider en un geste : lu, plus tard, pas intéressé.
3. **Direction** : sobre + un accent ocre (lampe de la vigie). Thème clair et sombre selon le système, soignés à égalité. Scène : téléphone dans les transports en plein jour, PC au bureau, chambre lumière tamisée le soir. Références : Linear (liste dense, clavier), Raycast (vitesse), Readwise Reader (lecture du détail).
4. **Périmètre** : prototype HTML interactif haute fidélité avec un export réel de la base de dev, validé dans le navigateur ; puis implémentation SvelteKit.
5. **Mise en page** :
   - Flux : une colonne de lignes denses séparées par des filets (pas de grille de cartes). En tête, barre des domaines (filtre) et repère « depuis ta dernière visite ». Chaque ligne : pastille de fiabilité (forme + libellé), titre, une ou deux lignes de résumé, métadonnées discrètes (domaines, sources indépendantes, « nouveau : … » en accent ocre, avertissement de relecture). Urgents regroupés en tête avec un marqueur sobre. Sujets à une source sans résumé : forme compacte (titre, extrait, source).
   - Détail (panneau à droite sur PC, plein écran sur mobile) : titre, fiabilité et raisons en clair ; résumé dont chaque phrase ouvre sa citation et sa source ; avertissements (relecture, fidélité non contrôlée, phrases retirées) ; chronologie du nouveau ; sources avec leur origine ; actions de tri.
   - Réglages : domaines avec interrupteur et niveau Tout / Important / Majeur, expliqué en une phrase.
6. **États** : flux vide (« Rien de nouveau depuis ce matin »), chargement (squelette sobre), erreur, premier lancement (choisir ses domaines), sujet sans résumé, résumé vide, non vérifié, relu avec problème, fiabilité non évaluée, tout trié.
7. **Interactions** : PC `j`/`k`, `Entrée`, `l` lu, `p` plus tard, `x` pas intéressé, `1` à `4` domaines ; mobile : glisser à droite lu, à gauche plus tard, plus des boutons visibles et un « annuler » quelques secondes. Aucune modale. Transitions courtes, mouvement coupé si le système le demande.
8. **Contenu** : niveaux et fiabilité expliqués simplement (« Fiable : source officielle et 3 sources indépendantes ») ; messages vides et d'erreur ; origines des sources en clair. Volume : 30 à 150 sujets par jour, résumés de 1 à 6 phrases.
9. **Références impeccable** : spatial, typographie, interaction, responsive, ux-writing.
10. **Décisions** : « pas intéressé » masque le sujet et sert aussi de vote négatif (table `votes`, valeur -1) pour apprendre des préférences. La police est choisie dans le prototype parmi plusieurs candidates.
