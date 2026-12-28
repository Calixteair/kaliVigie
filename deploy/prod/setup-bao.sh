#!/bin/sh
# Secrets de la prod de kaliVigie (à exécuter en root sur le VPS, token root OpenBao sur stdin).
# Génère les secrets absents (ceux déjà présents sont gardés) → policy + AppRole kalivigie-prod
# → /etc/bao/kalivigie/role_id et secret_id. L'agent.hcl vient du dépôt, installé par stack-sync
# au premier déploiement (tag signé). Idempotent. N'affiche aucun secret.
# MINIFLUX_API_KEY : emplacement vide à la création ; la clé ne naît que dans l'interface de Miniflux
# (Réglages > Clés d'API), puis se pose avec « set MINIFLUX_API_KEY » (voir README.md).
# Ne crée pas les clés de service (MINIFLUX_API_KEY, OPENROUTER_API_KEY, NVD_API_KEY, NTFY_*, DIGEST_HEURE, SMTP_*, KEYCLOAK_*)
# ni les réglages ajustables (LLM_BUDGET_MENSUEL_USD, SEUIL_IMPORTANT, SEUIL_MAJEUR, NIVEAU_PAR_DEFAUT, LLM_MODELE_*) :
# gardés à chaque relance. Seules KEYCLOAK_* sont requises par le compose de la prod (P6). Pour en poser une, saisie masquée au terminal (ssh -t),
# jamais dans un fichier ni dans l'historique : ajouter « set NOM » après le script.
# La commande exacte (accès SSH, élévation, source du token) est dans le dépôt d'infra privé.
#   ssh -t <hôte> ... setup-bao set OPENROUTER_API_KEY
set -eu
export BAO_ADDR=http://127.0.0.1:8200; read -r BAO_TOKEN; export BAO_TOKEN
STACK=kalivigie
# Clés facultatives de secret/kalivigie/prod/app : le worker, l'app et le compose les acceptent vides
OPTIONNELLES="MINIFLUX_API_KEY OPENROUTER_API_KEY NVD_API_KEY NTFY_URL NTFY_TOKEN DIGEST_HEURE SMTP_HOST SMTP_PORT SMTP_USER SMTP_PASSWORD MAIL_FROM KEYCLOAK_ISSUER KEYCLOAK_CLIENT_ID KEYCLOAK_CLIENT_SECRET LLM_BUDGET_MENSUEL_USD SEUIL_IMPORTANT SEUIL_MAJEUR NIVEAU_PAR_DEFAUT LLM_MODELE_JUGE LLM_MODELE_RESUME LLM_MODELE_FIDELITE LLM_MODELE_TRI LLM_MODELE_RELECTURE RESUME_MIN_ARTICLES"
# Alphanumérique seulement : les mots de passe entrent dans des URL sans échappement
rnd() { openssl rand -base64 96 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
# Contenu d'un secret en JSON. « {} » seulement si le secret n'existe pas encore ; toute autre
# erreur (OpenBao scellé, token refusé, réseau) arrête le script (set -eu, appel en affectation).
lire() {
  if out=$(bao kv get -format=json -mount=secret "$STACK/prod/$1" 2>&1); then
    printf '%s' "$out" | jq -c '.data.data'
  else
    case $out in
      *"No value found"*) echo '{}' ;;
      *) echo "bao kv get $1 : $out" >&2; return 1 ;;
    esac
  fi
}
# keep JSON CLÉ DÉFAUT : valeur de la clé, ou le défaut si elle est absente du secret
keep() { printf '%s' "$1" | jq -r --arg k "$2" --arg d "$3" '.[$k] // $d'; }
longueurs() { bao kv get -format=json -mount=secret "$STACK/prod/$1" | jq -r '.data.data | to_entries[] | "\(.key) \(.value|length) car."'; }

if [ "${1:-}" = set ]; then
  # Pose une clé optionnelle : valeur lue sans écho sur le terminal, transmise à bao par stdin
  case " $OPTIONNELLES " in *" ${2:-} "*) ;; *) echo "clé inconnue : ${2:-}"; exit 1 ;; esac
  [ -r /dev/tty ] || { echo "pas de terminal : lancer avec ssh -t"; exit 1; }
  printf 'Valeur de %s : ' "$2" >/dev/tty; stty -echo </dev/tty; read -r VALEUR </dev/tty; stty echo </dev/tty; echo >/dev/tty
  [ -n "$VALEUR" ] || { echo "valeur vide, rien posé"; exit 1; }
  printf '%s' "$VALEUR" | bao kv patch -mount=secret $STACK/prod/app "$2=-" >/dev/null
  unset VALEUR; echo "$2 posée"; exit 0
fi

PG=$(lire postgres); MF=$(lire miniflux); APP=$(lire app)

echo "== 1. secret/$STACK/prod/postgres"
# APP_DB_PASSWORD : mot de passe du rôle kalivigie_app (créé par le worker au démarrage : init-base)
jq -n --arg p "$(keep "$PG" POSTGRES_PASSWORD "$(rnd 32)")" --arg a "$(keep "$PG" APP_DB_PASSWORD "$(rnd 32)")" \
  '{POSTGRES_DB:"kalivigie", POSTGRES_USER:"kalivigie", POSTGRES_PASSWORD:$p, APP_DB_PASSWORD:$a}' \
  | bao kv put -mount=secret $STACK/prod/postgres - >/dev/null
longueurs postgres

echo "== 2. secret/$STACK/prod/miniflux"
jq -n --arg p "$(keep "$MF" MINIFLUX_DB_PASSWORD "$(rnd 32)")" --arg a "$(keep "$MF" MINIFLUX_ADMIN_PASSWORD "$(rnd 24)")" \
  '{MINIFLUX_DB_PASSWORD:$p, MINIFLUX_ADMIN_USERNAME:"admin", MINIFLUX_ADMIN_PASSWORD:$a}' \
  | bao kv put -mount=secret $STACK/prod/miniflux - >/dev/null
longueurs miniflux

echo "== 3. secret/$STACK/prod/app"
# Les clés de service déjà posées sont gardées ; les autres restent absentes (rendues vides)
jq -n --arg s "$(keep "$APP" SESSION_SECRET "$(rnd 64)")" \
  '{SESSION_SECRET:$s}' \
  | jq --argjson opt "$(for k in $OPTIONNELLES; do v=$(keep "$APP" "$k" ""); [ -z "$v" ] || jq -n --arg k "$k" --arg v "$v" '{($k):$v}'; done | jq -s 'add // {}')" '. + $opt' \
  | bao kv put -mount=secret $STACK/prod/app - >/dev/null
longueurs app

echo "== 4. policy + AppRole"
printf 'path "secret/data/%s/prod/*" { capabilities = ["read"] }\n' $STACK | bao policy write $STACK-prod-read - >/dev/null
bao write auth/approle/role/$STACK-prod token_policies=$STACK-prod-read token_ttl=1h token_max_ttl=4h secret_id_ttl=0 >/dev/null
install -d -m 700 /etc/bao/$STACK; umask 077
bao read -field=role_id auth/approle/role/$STACK-prod/role-id > /etc/bao/$STACK/role_id
[ -s /etc/bao/$STACK/secret_id ] || bao write -f -field=secret_id auth/approle/role/$STACK-prod/secret-id > /etc/bao/$STACK/secret_id
ls -l /etc/bao/$STACK | awk 'NR>1 {print $1, $5, $NF}'

echo "== 5. reste à poser à la main"
for k in MINIFLUX_API_KEY OPENROUTER_API_KEY; do
  [ -n "$(keep "$APP" "$k" "")" ] || echo "  $k absente (P1 / P3) : setup-bao.sh set $k"
done
for k in KEYCLOAK_ISSUER KEYCLOAK_CLIENT_ID KEYCLOAK_CLIENT_SECRET; do
  [ -n "$(keep "$APP" "$k" "")" ] || echo "  $k absente (P6, obligatoire pour déployer l'app) : setup-bao.sh set $k"
done
[ -n "$(keep "$APP" MINIFLUX_API_KEY "")" ] || echo "  (MINIFLUX_API_KEY : créer d'abord la clé dans l'interface de Miniflux, voir README.md)"
