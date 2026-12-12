-- P6 : interface web (vues enregistrées, repère « depuis ta dernière visite »).

-- Dernière visite : `visite_precedente_le` sert au repère « nouveau depuis ta dernière visite » ;
-- elle prend la valeur de `derniere_visite_le` quand une nouvelle visite commence (plus de 30 min d'écart).
alter table users
  add column derniere_visite_le  timestamptz,
  add column visite_precedente_le timestamptz;
comment on column users.visite_precedente_le is 'Début de la visite précédente : repère « nouveau depuis ta dernière visite »';

-- Accès : rôles Keycloak relus à chaque connexion (rôle client « admin » = inventaire global) ;
-- `session_epoch` est dans le cookie de session, l'incrémenter révoque toutes les sessions de l'utilisateur.
alter table users
  add column est_admin     boolean not null default false,
  add column session_epoch int     not null default 0;
comment on column users.est_admin is 'Rôle client Keycloak « admin » à la dernière connexion';
comment on column users.session_epoch is 'Numéro de génération des sessions : une déconnexion ou un refus l''incrémente';

-- Vues enregistrées : combinaisons de filtres nommées, propres à chaque utilisateur
create table vues (
  id       bigint generated always as identity primary key,
  user_id  bigint not null references users(id) on delete cascade,
  nom      text   not null check (length(nom) between 1 and 60),
  filtres  jsonb  not null default '{}',
  position int    not null default 0,
  cree_le  timestamptz not null default now(),
  unique (user_id, nom)
);
comment on table vues is 'Vues enregistrées (filtres nommés) de l''interface';

-- Recherche insensible aux accents : l'extension, un enveloppeur IMMUTABLE (unaccent ne l'est pas, il
-- ne peut donc pas servir dans une colonne générée) et un tsv qui l'utilise. Le worker n'écrit pas tsv.
create extension if not exists unaccent schema public;
create function unaccent_immutable(texte text) returns text
  language sql immutable parallel safe strict
  as $$ select public.unaccent('public.unaccent'::regdictionary, texte) $$;

drop index articles_tsv_idx;
alter table articles drop column tsv;
alter table articles add column tsv tsvector generated always as (
  setweight(to_tsvector('simple', unaccent_immutable(coalesce(titre, ''))), 'A') ||
  setweight(to_tsvector('simple', unaccent_immutable(left(coalesce(contenu, ''), 200000))), 'B')
) stored;
create index articles_tsv_idx on articles using gin (tsv);
