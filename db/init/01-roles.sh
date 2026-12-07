#!/bin/sh
# Init dev, exécuté une seule fois par l'image postgres sur un volume vide :
# crée le rôle et la base de Miniflux, séparés de ceux de kaliVigie, et le rôle applicatif
# kalivigie_app (login, ni superuser ni DDL ; ses droits sont accordés par 0001_init.sql).
# Valeurs de dev uniquement.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
create role miniflux login password 'miniflux';
create database miniflux owner miniflux;
create role kalivigie_app login password 'kalivigie_app' nosuperuser nocreatedb nocreaterole;
SQL
