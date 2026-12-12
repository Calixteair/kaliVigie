#!/usr/bin/env bash
# Realm Keycloak « vigie » de kaliVigie : inscription fermée, client confidentiel « kalivigie »
# (standard flow seul, PKCE S256), rôles du client « utilisateur » et « admin », mapper des rôles
# du client dans le jeton d'identité, premier compte avec les deux rôles.
#
# À lancer en root sur le VPS (accès au conteneur Keycloak : docker exec + kcadm.sh, comme
# kaliToeic ; les identifiants admin restent dans l'environnement du conteneur). jq est requis.
# Idempotent : relancé, il aligne le realm, le client et le mapper sur ce fichier, ne recrée rien
# d'existant, ne touche ni au secret du client ni au compte déjà créé (hors rôles).
#
# Aucun mot de passe ni secret dans ce script, et rien de sensible n'est affiché :
#  - le premier compte reçoit les actions « mettre à jour le mot de passe » et « vérifier l'adresse »
#    par mail, il choisit lui-même son mot de passe ;
#  - le secret du client va dans un fichier en mode 600 (--fichier-secret), à poser ensuite dans
#    OpenBao par « setup-bao.sh set KEYCLOAK_CLIENT_SECRET » (saisie masquée), puis à supprimer ;
#    il ne s'affiche que sur demande explicite (--afficher-secret).
#
# Le SMTP du realm n'est pas configuré ici : à faire dans la console (royaume vigie, Realm settings,
# Email, puis Test connection) avec le compte de service vigie@ de docker-mailserver. Sans SMTP, le
# mail du premier compte échoue : le script le dit, configurer le SMTP puis relancer avec
# --renvoyer-mail.
#
# Usage :
#   creer-realm.sh --utilisateur ID --email ADRESSE (--fichier-secret CHEMIN | --afficher-secret)
#                  [--renvoyer-mail] [--simulation]
#   --simulation : lit l'état de Keycloak, annonce ce qui serait fait, n'écrit rien dans Keycloak
#                  (seule une session kcadm temporaire est ouverte, dans /tmp du conteneur, puis
#                  supprimée), ne lit ni n'écrit le secret.
#
# Variables : KC_CONTENEUR (défaut « keycloak »).
set -euo pipefail

R=vigie
CLIENT=kalivigie
ORIGINE=https://vigie.calixteair.fr
KC_CONTENEUR=${KC_CONTENEUR:-keycloak}
SESSION_KC=/tmp/kcadm-vigie.config

SIMULATION=0
AFFICHER_SECRET=0
RENVOYER_MAIL=0
FICHIER_SECRET=
UTILISATEUR=
EMAIL=

usage() { sed -n '/^# Usage :/,/^# Variables/p' "$0" | sed '$d; s/^# \{0,1\}//'; }
echec() { echo "erreur : $*" >&2; exit 1; }

while (($#)); do
  case $1 in
    --simulation) SIMULATION=1 ;;
    --afficher-secret) AFFICHER_SECRET=1 ;;
    --renvoyer-mail) RENVOYER_MAIL=1 ;;
    --fichier-secret) FICHIER_SECRET=${2:?--fichier-secret exige un chemin}; shift ;;
    --utilisateur) UTILISATEUR=${2:?--utilisateur exige un identifiant}; shift ;;
    --email) EMAIL=${2:?--email exige une adresse}; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; echec "option inconnue : $1" ;;
  esac
  shift
done

[[ $UTILISATEUR =~ ^[a-z0-9._-]{3,64}$ ]] || echec "--utilisateur : 3 à 64 caractères parmi a-z 0-9 . _ -"
[[ $EMAIL =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || echec "--email : adresse invalide"
if ((AFFICHER_SECRET && ${#FICHIER_SECRET})); then echec "--afficher-secret et --fichier-secret s'excluent"; fi
if ((!SIMULATION && !AFFICHER_SECRET)) && [[ -z $FICHIER_SECRET ]]; then
  echec "indiquer --fichier-secret CHEMIN (mode 600) ou --afficher-secret"
fi
if [[ -n $FICHIER_SECRET ]]; then
  [[ -d $(dirname -- "$FICHIER_SECRET") ]] || echec "dossier introuvable : $(dirname -- "$FICHIER_SECRET")"
  [[ ! -L $FICHIER_SECRET ]] || echec "$FICHIER_SECRET est un lien symbolique"
fi
command -v jq >/dev/null || echec "jq est requis"

kc() { docker exec -i "$KC_CONTENEUR" /opt/keycloak/bin/kcadm.sh "$@" --config "$SESSION_KC"; }

# ecrire "description" ARGS_KCADM... : corps JSON éventuel sur stdin. Ne s'exécute pas en simulation.
ecrire() {
  local description=$1; shift
  if ((SIMULATION)); then
    cat >/dev/null
    echo "[simulation] $description"
  else
    # Sortie de kcadm (identifiants créés) gardée ; montrée seulement en cas d'échec
    local sortie
    sortie=$(kc "$@" 2>&1) || { echo "$sortie" >&2; echec "$description : échec de kcadm"; }
    echo "$description"
  fi
}

docker exec "$KC_CONTENEUR" sh -c '/opt/keycloak/bin/kcadm.sh config credentials --config "$1" --server http://localhost:8080 --realm master --user "$KEYCLOAK_ADMIN" --password "$KEYCLOAK_ADMIN_PASSWORD"' _ "$SESSION_KC" >/dev/null
trap 'docker exec "$KC_CONTENEUR" rm -f "$SESSION_KC"; unset SECRET' EXIT

# --- 1. Realm -------------------------------------------------------------------------------
# Inscription fermée, mot de passe oublié, adresse vérifiée, connexion en français, force brute.
REALM_JSON=$(cat <<'JSON'
{
  "realm": "vigie",
  "displayName": "kaliVigie",
  "enabled": true,
  "sslRequired": "external",
  "registrationAllowed": false,
  "registrationEmailAsUsername": false,
  "resetPasswordAllowed": true,
  "verifyEmail": true,
  "loginWithEmailAllowed": true,
  "duplicateEmailsAllowed": false,
  "editUsernameAllowed": false,
  "rememberMe": false,
  "passwordPolicy": "length(12) and notUsername and notEmail and passwordHistory(3)",
  "bruteForceProtected": true,
  "permanentLockout": false,
  "failureFactor": 5,
  "waitIncrementSeconds": 60,
  "maxFailureWaitSeconds": 900,
  "maxDeltaTimeSeconds": 43200,
  "quickLoginCheckMilliSeconds": 1000,
  "minimumQuickLoginWaitSeconds": 60,
  "internationalizationEnabled": true,
  "supportedLocales": ["fr", "en"],
  "defaultLocale": "fr"
}
JSON
)

REALM_EXISTE=0
if kc get "realms/$R" --fields realm >/dev/null 2>&1; then REALM_EXISTE=1; fi
if ((REALM_EXISTE)); then
  printf '%s' "$REALM_JSON" | ecrire "realm $R : réglages alignés" update "realms/$R" -f -
else
  printf '%s' "$REALM_JSON" | ecrire "realm $R : créé" create realms -f -
  ((SIMULATION)) || REALM_EXISTE=1
fi

# En simulation sur un realm absent, rien d'autre n'existe : on annonce les créations sans lire.
lire() { if ((REALM_EXISTE)); then kc "$@"; fi; }

# --- 2. Client confidentiel -----------------------------------------------------------------
# Standard flow seul, ni direct access grants ni implicit, PKCE S256, redirections de la prod.
CLIENT_JSON=$(jq -n --arg id "$CLIENT" --arg o "$ORIGINE" '{
  clientId: $id, name: "kaliVigie", enabled: true, protocol: "openid-connect",
  publicClient: false, clientAuthenticatorType: "client-secret",
  standardFlowEnabled: true, implicitFlowEnabled: false, directAccessGrantsEnabled: false,
  serviceAccountsEnabled: false, frontchannelLogout: false, fullScopeAllowed: true,
  rootUrl: $o, baseUrl: ($o + "/"),
  redirectUris: [($o + "/auth/callback")],
  webOrigins: [$o],
  attributes: {
    "pkce.code.challenge.method": "S256",
    "post.logout.redirect.uris": ($o + "/")
  }
}')

client_id() { lire get clients -r "$R" -q clientId="$CLIENT" --fields id --format csv --noquotes; }
CID=$(client_id)
if [[ -n $CID ]]; then
  printf '%s' "$CLIENT_JSON" | ecrire "client $CLIENT : réglages alignés" update "clients/$CID" -r "$R" -f -
else
  printf '%s' "$CLIENT_JSON" | ecrire "client $CLIENT : créé (secret généré par Keycloak)" create clients -r "$R" -f -
  CID=$(client_id)
fi

# --- 3. Rôles du client ---------------------------------------------------------------------
for role in utilisateur admin; do
  if [[ -n $CID ]] && lire get "clients/$CID/roles/$role" -r "$R" >/dev/null 2>&1; then
    echo "rôle $role : déjà présent"
  else
    ecrire "rôle $role : créé" create "clients/${CID:-?}/roles" -r "$R" -s "name=$role" </dev/null
  fi
done

# --- 4. Mapper « User Client Role » sur le jeton d'identité ---------------------------------
# L'app lit les rôles dans resource_access.kalivigie.roles du jeton d'identité.
MAPPER=$(jq -n --arg c "$CLIENT" '{
  name: "client roles", protocol: "openid-connect",
  protocolMapper: "oidc-usermodel-client-role-mapper",
  config: {
    "usermodel.clientRoleMapping.clientId": $c,
    "claim.name": "resource_access.${client_id}.roles",
    "jsonType.label": "String",
    "multivalued": "true",
    "id.token.claim": "true",
    "access.token.claim": "true",
    "userinfo.token.claim": "false"
  }
}')
MAPPER_ID=
if [[ -n $CID ]]; then
  MAPPER_ID=$(lire get "clients/$CID/protocol-mappers/models" -r "$R" | jq -r '.[] | select(.name == "client roles") | .id')
fi
if [[ -n $MAPPER_ID ]]; then
  printf '%s' "$MAPPER" | jq --arg id "$MAPPER_ID" '. + {id: $id}' \
    | ecrire "mapper client roles : aligné" update "clients/$CID/protocol-mappers/models/$MAPPER_ID" -r "$R" -f -
else
  printf '%s' "$MAPPER" | ecrire "mapper client roles : créé (jeton d'identité)" create "clients/${CID:-?}/protocol-mappers/models" -r "$R" -f -
fi

# --- 5. Premier utilisateur -----------------------------------------------------------------
# Sans mot de passe : il le choisit par le lien reçu par mail (SMTP du realm à configurer).
user_id() { lire get users -r "$R" -q username="$UTILISATEUR" -q exact=true --fields id --format csv --noquotes; }
UID_KC=$(user_id)
CREE=0
if [[ -n $UID_KC ]]; then
  echo "compte $UTILISATEUR : déjà présent (laissé tel quel, rôles réappliqués)"
else
  jq -n --arg u "$UTILISATEUR" --arg e "$EMAIL" \
    '{username: $u, email: $e, enabled: true, emailVerified: false,
      requiredActions: ["UPDATE_PASSWORD", "VERIFY_EMAIL"]}' \
    | ecrire "compte $UTILISATEUR : créé (sans mot de passe)" create users -r "$R" -f -
  UID_KC=$(user_id)
  CREE=1
fi
if [[ -n $UID_KC ]]; then
  ecrire "rôles utilisateur et admin du client $CLIENT attribués à $UTILISATEUR" \
    add-roles -r "$R" --uusername "$UTILISATEUR" --cclientid "$CLIENT" --rolename utilisateur --rolename admin </dev/null
else
  echo "[simulation] rôles utilisateur et admin du client $CLIENT attribués à $UTILISATEUR"
fi

# Mail des actions : à la création, ou sur demande (SMTP configuré après coup). Pas de mise à jour
# fusionnée (-n) : le point d'entrée n'accepte que PUT.
if ((CREE || RENVOYER_MAIL)); then
  if ((SIMULATION)); then
    echo "[simulation] mail UPDATE_PASSWORD et VERIFY_EMAIL envoyé à $EMAIL"
  elif printf '["UPDATE_PASSWORD","VERIFY_EMAIL"]' | kc update "users/$UID_KC/execute-actions-email" -r "$R" -n -f - >/dev/null 2>&1; then
    echo "mail des actions envoyé à $EMAIL"
  else
    echo "mail NON envoyé : configurer le SMTP du realm $R dans la console, puis relancer avec --renvoyer-mail" >&2
  fi
fi

# --- 6. Secret du client --------------------------------------------------------------------
if ((SIMULATION)); then
  echo "[simulation] secret du client : ni lu ni écrit"
else
  SECRET=$(kc get "clients/$CID/client-secret" -r "$R" | jq -j '.value // empty')
  [[ -n $SECRET ]] || echec "secret du client introuvable"
  if ((AFFICHER_SECRET)); then
    printf '%s\n' "$SECRET"
  else
    # Fichier créé en 600 avant d'y écrire le secret
    install -m 600 /dev/null "$FICHIER_SECRET"
    printf '%s' "$SECRET" >"$FICHIER_SECRET"
    echo "secret du client écrit dans $FICHIER_SECRET (mode 600, ${#SECRET} car.) : poser avec « setup-bao.sh set KEYCLOAK_CLIENT_SECRET », puis supprimer le fichier"
  fi
  unset SECRET
fi

echo "issuer : https://auth.calixteair.fr/realms/$R (KEYCLOAK_ISSUER) ; client : $CLIENT (KEYCLOAK_CLIENT_ID)"
