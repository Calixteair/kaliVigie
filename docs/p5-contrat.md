# P5 — contrat commun (diffusion)

Complète les contrats P0 à P6. Le digest du matin (mail HTML et ntfy) et les alertes immédiates pour l'urgent. Code : `worker/kalivigie_worker/diffusion/`.

## Migration

`db/migrations/0007_diffusion.sql`, colonnes de `users` (l'interface de la P6 les ajoutera aux réglages ; d'ici là, elles se posent en SQL, voir `deploy/prod/README.md`, étape 10) :

| Colonne | Défaut | Rôle |
|---|---|---|
| `digest_mail` | `true` | digest du matin par mail à `users.email` |
| `digest_ntfy` | `false` | digest du matin par ntfy (exige `ntfy_topic`) |
| `ntfy_topic` | `NULL` | topic ntfy de l'utilisateur, `NULL` = pas de ntfy ; lettres, chiffres, `-`, `_`, 64 au plus (contrainte `check`) |
| `alertes_urgentes` | `true` | alerte immédiate quand un sujet visible devient urgent |
| `alertes_amorcees_le` | `NULL` | technique : posée à la première passe des alertes de l'utilisateur (voir « Pas de rattrapage ») |

Ces réglages se modifient dans l'écran de réglages de l'app, section Notifications : digest par mail, alertes urgentes. Le topic est un secret : ne jamais l'afficher dans une page partagée ni le journaliser.

## Sélection par utilisateur (`selection.py`)

Même visibilité que l'interface, écrite en SQL équivalent à `cteBase` de `app/src/lib/server/donnees/base.ts` (toute évolution de l'un se reporte sur l'autre) :
- domaines de l'utilisateur : `user_packs`, un pack sans ligne vaut actif et `NIVEAU_PAR_DEFAUT` (la config du worker, `important` par défaut) ; domaine inactif : ses sujets ne comptent pas ;
- niveau : `tout` montre tout sujet actif ; `important` et `majeur` exigent `importance >= SEUIL_IMPORTANT` / `SEUIL_MAJEUR`, ou un sujet urgent ;
- urgent : `urgent_criticite`, ou (sans criticité) une ligne `sujet_articles.urgent` ;
- statut de l'utilisateur : même calcul que l'app (`archive` > `plus_tard` > `lu`) ; les sujets `lu` et `pas_interesse` sont exclus, `a_trier` et `plus_tard` restent ;
- un sujet dans plusieurs domaines visibles n'apparaît qu'une fois, dans le premier (ordre alphabétique des identifiants de pack : cyber, fuites, geopolitique, ia, reglementation).

## Digest du matin (`digest.py`, `gabarits.py`, `mail.py`, `ntfy.py`)

- **Quand** : la tâche `digest` du planificateur tourne toutes les 10 minutes. Pour chaque utilisateur et chaque canal activé, elle envoie si `DIGEST_HEURE` (heure de Paris, 7 par défaut) est passée et qu'aucun digest de ce canal n'est parti depuis cette heure aujourd'hui. L'heure se calcule dans Postgres (`Europe/Paris`) : pas de dépendance à `tzdata`. Un passage qui trouve la sélection vide n'envoie rien et ne journalise rien : il recommence au passage suivant, le premier qui trouve du nouveau envoie le digest du jour.
- **Contenu** : sujets visibles ayant un événement `nouveau` (`evenements_sujet.cree_le`, heure d'insertion, pas la date de l'article) depuis le dernier digest envoyé sur ce canal (`notifications`, type `digest`). Sans digest précédent : 24 h ; après une longue panne : 7 jours au plus.
- **« À retenir »** : les 3 sujets les plus importants, **sans LLM**, ordre déterministe : urgent, puis importance, puis nombre de sources indépendantes, puis identifiant. Ils figurent aussi dans leur section de domaine.
- **Sections** : une par domaine (dans l'ordre ci-dessus), 10 sujets détaillés au plus, le reste compté (« N autres sujets dans l'app »). Un sujet : fiabilité (forme et libellé : ● Fiable, ◆ À confirmer, ▲ Fragile, ○ Non évaluée ; la couleur ne vient qu'en plus), mention « Urgent » s'il l'est, « Te concerne » ou la criticité, titre en lien vers `ORIGINE_APP/?s=<id>`, première phrase du résumé (sinon début de l'article).
- **Mail** : HTML sobre aux valeurs hexadécimales de `DESIGN.md` (neutres réchauffés, ocre en simple filet de tête et liens, aucun bandeau rouge, thème sombre par `prefers-color-scheme`), version texte, `List-Unsubscribe: <ORIGINE_APP/reglages>`. Tout texte venu du web est échappé (`html.escape`) ; l'objet du mail ne contient que le nombre de sujets. SMTP en submission (`SMTP_PORT`, 587 par défaut) avec STARTTLS vérifié, délai de 20 s.
- **ntfy** : « 12 nouveaux sujets, 2 te concernent » puis les 3 titres à retenir, clic vers l'app. Publication JSON sur `NTFY_URL` (le topic est dans le corps), jeton `Authorization: Bearer` si `NTFY_TOKEN`, délais de 10 s (5 s de connexion).
- **CLI** : `python -m kalivigie_worker digest` (les digests dus), `digest --force --user ID` (envoi immédiat pour une personne, ignore l'heure et le « déjà envoyé »), `digest --apercu --user ID [--sortie FICHIER]` (écrit le HTML, n'envoie ni ne journalise ; défaut `digest-apercu-<id>.html`).

## Alertes immédiates (`alertes.py`)

- Exécutées par la commande et la tâche `intelligence` **après** le passage (`__main__.intelligence`), sauf si un autre processus tient le verrou de l'intelligence. `intelligence.py` n'est pas modifié.
- Un sujet **visible** (même sélection que ci-dessus) et **urgent**, sans ligne `notifications` de type `urgent` pour cet utilisateur, et dont l'activité (`greatest(maj_le, dernier_nouveau_le)`) date de moins de 3 jours, est à signaler : ntfy (priorité haute) si l'utilisateur a un topic et que `NTFY_URL` est posée, sinon un mail court.
- **Envoi groupé** : un seul envoi par utilisateur réunit tous les urgents en attente, 10 au plus ; le reste part à l'envoi suivant. Avec un seul sujet, le rendu est détaillé (titre du sujet en objet, clic vers `?s=<id>`) ; avec plusieurs, l'objet est « kaliVigie : N alertes urgentes ». Une ligne `notifications` par sujet, toutes à la même date.
- **Intervalle** : au plus un envoi par heure et par utilisateur (`INTERVALLE_ALERTES`). Entre deux envois, les urgents s'accumulent.
- `alertes_urgentes = false` ou aucun canal disponible : aucune alerte, et les urgents visibles sont marqués notifiés sans envoi (voir « Pas de rattrapage »).
- **Pas de double envoi** : le contrôle se fait avant l'envoi (aucune ligne `urgent` pour l'utilisateur et le sujet, tous canaux), l'écriture s'appuie sur l'index unique partiel `notifications_urgent_uniq` (`on conflict do nothing`), et un verrou consultatif (`LOCK_DIFFUSION`, commun au digest) sérialise les envois.
- **Pas de rattrapage** : à la première passe d'un utilisateur (`alertes_amorcees_le` nul, y compris un utilisateur créé plus tard), tous les urgents visibles sont marqués notifiés sans envoi, puis `alertes_amorcees_le` est posée. Il en va de même à chaque passe où les alertes sont coupées (préférence ou aucun canal) : réactiver les alertes n'envoie que ce qui arrive ensuite. Ces lignes de marquage sont antidatées d'une heure : elles ne retardent pas la première vraie alerte.

## Robustesse

- SMTP ou ntfy en panne : un avertissement sans adresse, sans topic ni texte d'article (identifiant d'utilisateur, canal et nom de l'exception seulement) ; rien n'est écrit dans `notifications`, le passage suivant (10 minutes) réessaie une fois, sans boucle. Un envoi groupé en échec n'écrit rien : tous ses sujets repartent au passage suivant.
- Une ligne de `notifications` n'est écrite **qu'après** le succès de l'envoi, à l'heure du passage (le « déjà envoyé aujourd'hui » repose sur cette ligne).
- Écriture en échec après un envoi réussi : une erreur est journalisée (utilisateur, nombre de sujets) et l'exception remonte. L'alerte sera renvoyée au passage suivant.
- Pas de redirection suivie, destinataire et topic validés avant l'envoi (une adresse avec retour à la ligne est refusée), titres du web nettoyés sur une ligne.
- Sans `ORIGINE_APP`, ni digest ni alerte (avertissement) : aucun lien correct n'est possible. Sans `SMTP_HOST` et `MAIL_FROM`, pas de mail ; sans `NTFY_URL`, pas de ntfy.

## Configuration

`DIGEST_HEURE` (0 à 23, défaut 7), `ORIGINE_APP` (URL http(s) sans identifiants ni requête, `/` final retiré), `NTFY_URL`, `NTFY_TOKEN` (facultatif), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` : `config.py`, les deux `compose.yaml` (`ORIGINE_APP` est fixé à `https://vigie.calixteair.fr` en prod), `.env.example`, `agent.hcl` et `setup-bao.sh` (`NTFY_URL`, `NTFY_TOKEN`, `DIGEST_HEURE`, `SMTP_*`). `NTFY_TOPIC` (global) disparaît : le topic est par utilisateur. Mise en place du mail de service et de ntfy : `deploy/prod/README.md`, étape 10.
