# Policy OpenBao kalivigie-prod-read, portée par l'AppRole kalivigie-prod (bao-agent@kalivigie).
# Pour référence et relecture : c'est deploy/prod/setup-bao.sh qui l'écrit dans OpenBao.

path "secret/data/kalivigie/prod/*" {
  capabilities = ["read"]
}
