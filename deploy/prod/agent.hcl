# bao-agent de la prod (stack kalivigie) : rend /run/kalivigie/.env (tmpfs) pour bao-deploy.sh.
# Installé par stack-sync dans /etc/bao/kalivigie/ ; ce qu'il peut lire est borné par la policy
# kalivigie-prod-read (secret/kalivigie/prod/*), créée hors CI par deploy/prod/setup-bao.sh.
# Contraintes de la politique stack-sync : tout fichier sous /run/kalivigie/, identifiants sous
# /etc/bao/kalivigie/, adresse locale d'OpenBao, aucune commande exécutée.

pid_file = "/run/kalivigie/agent.pid"

vault {
  address = "http://127.0.0.1:8200"
}

auto_auth {
  method "approle" {
    config = {
      role_id_file_path                   = "/etc/bao/kalivigie/role_id"
      secret_id_file_path                 = "/etc/bao/kalivigie/secret_id"
      remove_secret_id_file_after_reading = false
    }
  }

  sink "file" {
    config = {
      path = "/run/kalivigie/.bao-token"
      mode = 0600
    }
  }
}

template_config {
  exit_on_retry_failure         = true
  static_secret_render_interval = "1h"
}

# Réglages ajustables sans nouvelle version (« setup-bao.sh set NOM », puis bao-deploy.sh kalivigie) :
# LLM_BUDGET_MENSUEL_USD, SEUIL_IMPORTANT, SEUIL_MAJEUR, NIVEAU_PAR_DEFAUT, DIGEST_HEURE et les
# LLM_MODELE_*. Absents ou vides, le compose applique ses défauts (${VAR:-défaut}).
# MINIFLUX_API_KEY (secret .../app) : clé créée dans l'interface de Miniflux puis posée par
# « setup-bao.sh set MINIFLUX_API_KEY » ; rendue vide tant qu'elle n'existe pas.
template {
  destination = "/run/kalivigie/.env"
  perms       = "0640"
  contents    = <<EOT
{{ with secret "secret/data/kalivigie/prod/postgres" }}
POSTGRES_DB={{ .Data.data.POSTGRES_DB }}
POSTGRES_USER={{ .Data.data.POSTGRES_USER }}
POSTGRES_PASSWORD={{ .Data.data.POSTGRES_PASSWORD }}
APP_DB_PASSWORD={{ .Data.data.APP_DB_PASSWORD }}
{{ end }}
{{ with secret "secret/data/kalivigie/prod/miniflux" }}
MINIFLUX_DB_PASSWORD={{ .Data.data.MINIFLUX_DB_PASSWORD }}
MINIFLUX_ADMIN_USERNAME={{ .Data.data.MINIFLUX_ADMIN_USERNAME }}
MINIFLUX_ADMIN_PASSWORD={{ .Data.data.MINIFLUX_ADMIN_PASSWORD }}
{{ end }}
{{ with secret "secret/data/kalivigie/prod/app" }}
MINIFLUX_API_KEY={{ or .Data.data.MINIFLUX_API_KEY "" }}
OPENROUTER_API_KEY={{ or .Data.data.OPENROUTER_API_KEY "" }}
NVD_API_KEY={{ or .Data.data.NVD_API_KEY "" }}
NTFY_URL={{ or .Data.data.NTFY_URL "" }}
NTFY_TOKEN={{ or .Data.data.NTFY_TOKEN "" }}
DIGEST_HEURE={{ or .Data.data.DIGEST_HEURE "" }}
LLM_BUDGET_MENSUEL_USD={{ or .Data.data.LLM_BUDGET_MENSUEL_USD "" }}
SEUIL_IMPORTANT={{ or .Data.data.SEUIL_IMPORTANT "" }}
SEUIL_MAJEUR={{ or .Data.data.SEUIL_MAJEUR "" }}
NIVEAU_PAR_DEFAUT={{ or .Data.data.NIVEAU_PAR_DEFAUT "" }}
LLM_MODELE_JUGE={{ or .Data.data.LLM_MODELE_JUGE "" }}
LLM_MODELE_RESUME={{ or .Data.data.LLM_MODELE_RESUME "" }}
LLM_MODELE_FIDELITE={{ or .Data.data.LLM_MODELE_FIDELITE "" }}
LLM_MODELE_TRI={{ or .Data.data.LLM_MODELE_TRI "" }}
LLM_MODELE_RELECTURE={{ or .Data.data.LLM_MODELE_RELECTURE "" }}
RESUME_MIN_ARTICLES={{ or .Data.data.RESUME_MIN_ARTICLES "" }}
SMTP_HOST={{ or .Data.data.SMTP_HOST "" }}
SMTP_PORT={{ or .Data.data.SMTP_PORT "" }}
SMTP_USER={{ or .Data.data.SMTP_USER "" }}
SMTP_PASSWORD={{ or .Data.data.SMTP_PASSWORD "" }}
MAIL_FROM={{ or .Data.data.MAIL_FROM "" }}
SESSION_SECRET={{ .Data.data.SESSION_SECRET }}
KEYCLOAK_ISSUER={{ or .Data.data.KEYCLOAK_ISSUER "" }}
KEYCLOAK_CLIENT_ID={{ or .Data.data.KEYCLOAK_CLIENT_ID "" }}
KEYCLOAK_CLIENT_SECRET={{ or .Data.data.KEYCLOAK_CLIENT_SECRET "" }}
{{ end }}
EOT
}
