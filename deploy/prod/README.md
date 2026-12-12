# Production kaliVigie (vigie.calixteair.fr)

Rien n'est déployé en P0 : ces fichiers sont posés d'avance. Le déploiement se fait par un tag `vX.Y.Z` signé, comme kaliToeic : stack-sync épingle les images, installe `compose.yaml` et `agent.hcl`, puis relance par `bao-deploy.sh kalivigie`.

## À faire côté VPS, une seule fois

La procédure exacte (accès au VPS, élévation de droits, source du token OpenBao, chemins) vit dans le dépôt d'infra privé ; ce dépôt public n'en donne que le principe.

1. **Politique stack-sync** : ajouter la politique de la stack `kalivigie` dans le dépôt d'infra privé. Images à autoriser :
   - `registry.calixteair.fr/kalivigie/kalivigie` (tags `vX.Y.Z-worker` et `vX.Y.Z-app`)
   - `pgvector/pgvector:0.8.0-pg16`
   - `miniflux/miniflux:2.3.6`

   Réseaux : `internal`, `egress` (créé par la stack) et `nginx-reverse-proxy` (externe, app seule).
2. **Secrets** : lancer `setup-bao.sh` sur le VPS en root, token root OpenBao sur stdin. Il crée les secrets Postgres (dont `APP_DB_PASSWORD`), Miniflux, l'app et l'AppRole `kalivigie-prod`. Les clés de service (`MINIFLUX_API_KEY`, `OPENROUTER_API_KEY`, `NVD_API_KEY` (optionnelle : clé NVD, 50 requêtes par 30 s au lieu de 5), ntfy, SMTP, `DIGEST_HEURE`, Keycloak) se posent ensuite avec `setup-bao.sh set NOM`. `MINIFLUX_API_KEY` reste vide tant que l'étape 6 n'est pas faite : le worker synchronise alors les packs dans sa base mais ne parle pas à Miniflux.
3. **Harbor** : projet `kalivigie` et identifiants dans `cicd/harbor/kalivigie`.
4. **Rôles Postgres** : après le premier démarrage de `kalivigie-db`, créer dans l'instance (mots de passe = `MINIFLUX_DB_PASSWORD` et `APP_DB_PASSWORD` d'OpenBao, jamais écrits en clair) :
   ```sql
   create role miniflux login password '...';
   create database miniflux owner miniflux;
   create role kalivigie_app login password '...' nosuperuser nocreatedb nocreaterole;
   ```
   Relancer `kalivigie-miniflux`. Les droits de `kalivigie_app` (données seulement, aucun DDL) sont accordés par `0001_init.sql` si le rôle existe ; si le rôle est créé après le premier démarrage du worker, rejouer le bloc `do` final de ce fichier à la main.
5. **Reverse proxy** : hôte `vigie.calixteair.fr` vers `kalivigie-app:3000`, certificat TLS. Miniflux n'est pas exposé.
6. **Clé API Miniflux** (après le premier démarrage de `kalivigie-miniflux`, qui n'est pas exposé) : se connecter à son interface par un tunnel SSH vers le conteneur (compte `MINIFLUX_ADMIN_USERNAME` / `MINIFLUX_ADMIN_PASSWORD` d'OpenBao), Réglages > Clés d'API > Créer une nouvelle clé d'API, puis la poser avec `setup-bao.sh set MINIFLUX_API_KEY` (saisie masquée) et relancer la stack par `bao-deploy.sh kalivigie` pour que l'agent la rende. Le worker crée alors les catégories et les flux des packs à son démarrage, puis toutes les heures.
7. **Keycloak** (obligatoire pour déployer l'app : `KEYCLOAK_*` sont en `:?err` dans `compose.yaml`) :
   - Dans le realm choisi, créer un client OpenID Connect `kalivigie` : **Client authentication** activée (client confidentiel), flux **Standard flow** seul (ni *Direct access grants* ni *Implicit*), PKCE `S256` imposé (Advanced > *Proof Key for Code Exchange Code Challenge Method*).
   - **Valid redirect URIs** : `https://vigie.calixteair.fr/auth/callback`. **Valid post logout redirect URIs** : `https://vigie.calixteair.fr/`. **Web origins** : vide.
   - Onglet Credentials : copier le secret du client. Le poser avec `setup-bao.sh set KEYCLOAK_CLIENT_SECRET` (saisie masquée), puis `KEYCLOAK_CLIENT_ID` (`kalivigie`) et `KEYCLOAK_ISSUER` (URL du realm, `https://<keycloak>/realms/<realm>`, sans `/` final) de la même façon.
   - L'app lit `KEYCLOAK_ISSUER/.well-known/openid-configuration`, vérifie la signature, `iss`, `aud`, `azp`, `exp`, `iat` et `nonce` du jeton d'identité, et déconnecte aussi de Keycloak (`end_session_endpoint`, avec `id_token_hint`) à la déconnexion. Elle ne demande ni ne garde de jeton d'accès ou de rafraîchissement ; le jeton d'identité n'est conservé que dans un cookie `HttpOnly` signé d'une heure, pour la déconnexion.
   - Le conteneur `kalivigie-app` joint Keycloak par `nginx-reverse-proxy` (sortie Internet). Relancer ensuite la stack par `bao-deploy.sh kalivigie`.

   **Rôles et accès** (l'accès à l'app est décidé par Keycloak) :
   - **Rôles du client** : dans le client `kalivigie`, onglet *Roles*, créer `utilisateur` (peut se connecter) et `admin` (modifie l'inventaire global, qui est commun à tous). `admin` ne donne pas `utilisateur` : attribuer les deux à un administrateur.
   - **Mapper sur le jeton d'identité** : l'app lit les rôles dans `resource_access.kalivigie.roles` du **jeton d'identité**, où Keycloak ne les met pas par défaut. Client `kalivigie` > *Client scopes* > `kalivigie-dedicated` > *Add mapper* > *By configuration* > **User Client Role** : *Client ID* `kalivigie`, *Multivalued* activé, *Token Claim Name* `resource_access.${client_id}.roles`, *Claim JSON Type* `String`, **Add to ID token** activé (access token facultatif). Si *Full scope allowed* est désactivé (onglet *Client scopes* > *Scope*), autoriser aussi les deux rôles dans le scope du client, sinon ils n'apparaissent pas.
   - **Attribution** : *Users* > l'utilisateur > *Role mapping* > *Assign role* > filtrer par *clients* > `kalivigie` `utilisateur` (et `admin` si besoin). Ne jamais mettre ces rôles dans les rôles par défaut du realm (*Realm settings* > *User registration* > *Default roles*).
   - **Fermer l'auto-inscription** : *Realm settings* > *Login* > *User registration* désactivé (et *Forgot password* / *Remember me* au choix). Sans cela, n'importe qui pourrait créer un compte du realm ; il serait refusé par l'app (403, aucun utilisateur créé) mais le realm reste ouvert.
   - **À la connexion** : sans le rôle `utilisateur`, l'app répond 403 avec un message clair et ne crée rien ; un compte déjà connu qui perd le rôle voit ses droits retirés et toutes ses sessions révoquées. Le rôle `admin` est relu à chaque connexion (`users.est_admin`) ; un retrait prend effet à la prochaine connexion de la personne, ou tout de suite en incrémentant `session_epoch` (ci-dessous).
   - **Sessions** : cookie signé de 14 jours glissants, 30 jours au plus, vérifié à chaque requête contre `users.session_epoch` (lecture en base, cache de 60 s). La déconnexion incrémente l'epoch de l'utilisateur et invalide toutes ses sessions. Révoquer quelqu'un sans attendre : `update users set session_epoch = session_epoch + 1, est_admin = false where oidc_sub = '<sub>';` (effet sous 60 s).
   - **Coupe-circuit** : changer `SESSION_SECRET` (`setup-bao.sh set SESSION_SECRET`, puis `bao-deploy.sh kalivigie`) invalide d'un coup tous les cookies de session et de connexion en cours ; tout le monde doit se reconnecter.
8. **Sauvegarde** : le volume `kalivigie_db_data` (kaliVigie et Miniflux dans la même instance) doit rester couvert par `vps-backup.sh`.
9. **Migrations** : le worker applique `db/migrations` à son démarrage.
10. **Diffusion (P5)** : digest du matin et alertes urgentes. Rien ne part tant que les clés ci-dessous sont vides (le worker le journalise, sans erreur).
    - **Compte de service mail** : sur docker-mailserver, créer la boîte `vigie@calixteair.fr` (`setup email add vigie@calixteair.fr`, mot de passe long et aléatoire). Le worker s'y connecte en submission 587 avec STARTTLS (le certificat du serveur doit être valide pour son nom d'hôte). Poser, avec `setup-bao.sh set` : `SMTP_HOST` (nom d'hôte du serveur mail, joignable depuis le réseau `egress`), `SMTP_PORT` (`587`), `SMTP_USER` (`vigie@calixteair.fr`), `SMTP_PASSWORD`, `MAIL_FROM` (`kaliVigie <vigie@calixteair.fr>`). Le destinataire est `users.email`, rempli à la connexion OIDC. Les mails sortent par le serveur du domaine (SPF et DKIM de `calixteair.fr`) : vérifier qu'un `digest --force` arrive bien dans la boîte, hors spams, avant de compter dessus.
    - **ntfy** : `NTFY_URL` (adresse du serveur, par exemple `https://ntfy.calixteair.fr`) et, si le serveur exige une authentification, `NTFY_TOKEN` (jeton d'un compte autorisé à publier). Le topic est **par utilisateur** (`users.ntfy_topic`) : un topic ntfy tient lieu de mot de passe, le choisir long et aléatoire (`openssl rand -hex 16`), l'ajouter dans l'application ntfy du téléphone, puis l'enregistrer à la main tant que la P6 n'a pas d'écran pour cela : `update users set ntfy_topic = '<topic>', digest_ntfy = true where email = '<adresse>';`. Un topic ne contient que des lettres, chiffres, `-` et `_` (64 au plus).
    - **Heure** : `DIGEST_HEURE` (7 par défaut, heure de Paris, entier de 0 à 23). Le worker vérifie toutes les 10 minutes et envoie le digest du jour au premier passage qui suit cette heure, une fois par jour, par utilisateur et par canal ; un digest sans nouveau sujet n'est pas envoyé.
    - **Premier déploiement** : les sujets déjà urgents sont marqués comme notifiés sans envoi, aucune alerte de rattrapage. Essai à blanc sans rien envoyer : `docker exec kalivigie-worker python -m kalivigie_worker digest --apercu --user <id> --sortie /tmp/apercu.html`. Envoi réel immédiat à une seule personne : `digest --force --user <id>`.
    - **Désinscription** : chaque mail porte `List-Unsubscribe` vers `/reglages`. En attendant l'écran de la P6 : `update users set digest_mail = false, alertes_urgentes = false where email = '<adresse>';`.
