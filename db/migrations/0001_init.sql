-- Schéma initial de kaliVigie : utilisateurs, packs, sources, articles, sujets, retours, journal LLM.
-- Appliqué par « python -m kalivigie_worker migrate », dans une transaction.

create extension if not exists vector;

-- Types énumérés
create type niveau_veille  as enum ('tout', 'important', 'majeur');
-- Valeurs sans accents : le chargeur de packs normalise les libellés (référence -> reference, etc.)
create type niveau_source  as enum ('officiel', 'reference', 'media', 'blog', 'communaute');
create type statut_article as enum ('nouveau', 'ecarte', 'rattache');
create type fiabilite      as enum ('verte', 'orange', 'rouge');
create type etat_sujet     as enum ('actif', 'dormant', 'archive');
create type type_feedback  as enum ('lu', 'plus_tard', 'archive');
create type canal_notification as enum ('mail', 'ntfy');
create type type_notification  as enum ('digest', 'urgent');

-- Utilisateurs (identité fournie par OIDC)
create table users (
  id          bigint generated always as identity primary key,
  oidc_sub    text not null unique,
  email       text,
  nom_affiche text,
  cree_le     timestamptz not null default now()
);
comment on column users.oidc_sub is 'Identifiant stable du compte chez le fournisseur OIDC (claim sub)';

-- Packs de domaine (copie de packs/*.yaml chargée par le worker)
create table packs (
  id         text primary key,
  nom        text not null,
  version    int not null default 1,
  definition jsonb not null,
  maj_le     timestamptz not null default now()
);
comment on table packs is 'Définition des domaines de veille, issue des fichiers YAML du dépôt';

-- Niveau de veille choisi par l''utilisateur pour chaque pack
create table user_packs (
  user_id bigint not null references users(id) on delete cascade,
  pack_id text   not null references packs(id) on delete cascade,
  niveau  niveau_veille not null default 'important',
  actif   boolean not null default true,
  primary key (user_id, pack_id)
);

-- Sources (flux RSS ou connecteurs)
create table sources (
  id               bigint generated always as identity primary key,
  url              text not null unique,
  nom              text not null,
  niveau           niveau_source not null,
  primaire         boolean not null default false,
  origine          text,
  miniflux_feed_id bigint unique,
  actif            boolean not null default true
);
comment on column sources.primaire is 'Source primaire (émetteur du fait : éditeur, autorité, texte officiel)';
comment on column sources.origine  is 'Origine déclarée de la source, utile en géopolitique (officiel RU, agence, OSINT...)';

create table pack_sources (
  pack_id   text   not null references packs(id)   on delete cascade,
  source_id bigint not null references sources(id) on delete cascade,
  primary key (pack_id, source_id)
);
create index pack_sources_source_idx on pack_sources (source_id);

-- Articles collectés
create table articles (
  id                bigint generated always as identity primary key,
  source_id         bigint not null references sources(id) on delete restrict,
  miniflux_entry_id bigint,
  url               text not null unique,
  titre             text not null,
  contenu           text not null default '',
  langue            text,
  publie_le         timestamptz,
  collecte_le       timestamptz not null default now(),
  empreinte         text not null,
  embedding         vector(384),
  entites           jsonb not null default '{}',
  statut            statut_article not null default 'nouveau',
  tsv               tsvector generated always as (
                      setweight(to_tsvector('simple', coalesce(titre, '')), 'A') ||
                      setweight(to_tsvector('simple', left(coalesce(contenu, ''), 200000)), 'B')
                    ) stored
);
comment on column articles.url is 'URL canonisée par le worker (seule unicité des articles)';
comment on column articles.empreinte is 'Hash du texte normalisé : un doublon de contenu est gardé avec statut ecarte';
comment on column articles.source_id is 'restrict : une source se désactive par sources.actif, elle ne se supprime pas';
comment on column articles.embedding is 'multilingual-e5-small, 384 dimensions';
comment on column articles.entites   is 'Entités extraites (CVE, numéros de texte, produits...) par type';
create index articles_source_idx    on articles (source_id);
-- Pas d'index HNSW sur embedding : aucune requête ne l'utilise. À ajouter si une recherche
-- d'articles par similarité apparaît.
create index articles_empreinte_idx on articles (empreinte);
create unique index articles_miniflux_entry_idx on articles (source_id, miniflux_entry_id);
create index articles_tsv_idx       on articles using gin (tsv);
create index articles_entites_idx   on articles using gin (entites);
create index articles_statut_idx    on articles (statut, collecte_le);

-- Sujets : regroupements d'articles sur un même fait
create table sujets (
  id                 bigint generated always as identity primary key,
  titre              text not null,
  resume             jsonb not null default '[]',
  resume_verifie     boolean not null default false,
  fiabilite          fiabilite,
  fiabilite_raisons  jsonb not null default '[]',
  importance         real not null default 0,
  domaines           text[] not null default '{}',
  centroide          vector(384),
  etat               etat_sujet not null default 'actif',
  cree_le            timestamptz not null default now(),
  maj_le             timestamptz not null default now(),
  dernier_nouveau_le timestamptz,
  resume_le          timestamptz,
  avertissement      text
);
comment on column sujets.resume is 'Liste de {phrase, article_id, citation}';
comment on column sujets.resume_verifie is 'Vrai si chaque citation a été retrouvée dans l''article cité';
comment on column sujets.avertissement is 'Message de la relecture anti-biais, affiché sur la carte';
create index sujets_centroide_idx on sujets using hnsw (centroide vector_cosine_ops);
create index sujets_domaines_idx  on sujets using gin (domaines);
create index sujets_etat_idx      on sujets (etat, maj_le);

-- Un article peut appartenir à plusieurs sujets (bulletin couvrant plusieurs CVE)
create table sujet_articles (
  sujet_id   bigint not null references sujets(id)   on delete cascade,
  article_id bigint not null references articles(id) on delete cascade,
  ajoute_le  timestamptz not null default now(),
  apporte    boolean,
  apport     text not null default '',
  urgent     boolean not null default false,
  primary key (sujet_id, article_id)
);
create index sujet_articles_article_idx on sujet_articles (article_id);
comment on column sujet_articles.apporte is 'Verdict du tri : l''article apporte du nouveau (null tant que non jugé)';

-- Historique du nouveau d'un sujet
create table evenements_sujet (
  id          bigint generated always as identity primary key,
  sujet_id    bigint not null references sujets(id) on delete cascade,
  type        text not null,
  description text not null,
  article_id  bigint references articles(id) on delete set null,
  cree_le     timestamptz not null default now()
);
create index evenements_sujet_idx on evenements_sujet (sujet_id, cree_le);
create index evenements_sujet_article_idx on evenements_sujet (article_id);

-- Vote de l'utilisateur sur un sujet (1 = utile, -1 = pas utile), un seul par sujet
create table votes (
  user_id  bigint not null references users(id)  on delete cascade,
  sujet_id bigint not null references sujets(id) on delete cascade,
  valeur   smallint not null check (valeur in (-1, 1)),
  cree_le  timestamptz not null default now(),
  primary key (user_id, sujet_id)
);
create index votes_sujet_idx on votes (sujet_id);

-- État de lecture d'un sujet pour l'utilisateur
create table feedback (
  user_id  bigint not null references users(id)  on delete cascade,
  sujet_id bigint not null references sujets(id) on delete cascade,
  type     type_feedback not null,
  cree_le  timestamptz not null default now(),
  primary key (user_id, sujet_id, type)
);
create index feedback_sujet_idx on feedback (sujet_id);

-- Journal des appels LLM (coût, latence, erreurs)
create table llm_calls (
  id             bigint generated always as identity primary key,
  tache          text not null,
  modele         text not null,
  tokens_entree  int not null default 0,
  tokens_sortie  int not null default 0,
  cout_usd       numeric(12,6) not null default 0,
  latence_ms     int not null default 0,
  statut         text not null,
  erreur         text,
  sujet_id       bigint references sujets(id) on delete set null,
  article_id     bigint references articles(id) on delete set null,
  cree_le        timestamptz not null default now()
);
create index llm_calls_sujet_idx   on llm_calls (sujet_id);
create index llm_calls_article_idx on llm_calls (article_id);
create index llm_calls_cree_le_idx on llm_calls (cree_le);

-- Notifications envoyées (digest, alertes urgentes)
create table notifications (
  id        bigint generated always as identity primary key,
  user_id   bigint not null references users(id) on delete cascade,
  sujet_id  bigint references sujets(id) on delete cascade,
  canal     canal_notification not null,
  type      type_notification not null,
  envoye_le timestamptz not null default now()
);
create index notifications_user_idx on notifications (user_id, envoye_le);
-- Une alerte urgente ne part qu'une fois par utilisateur, sujet et canal
create unique index notifications_urgent_uniq on notifications (user_id, sujet_id, canal, type)
  where type = 'urgent';

-- Droits du rôle applicatif kalivigie_app (créé hors migration : db/init en dev, deploy/prod/README.md
-- en prod). Lecture/écriture des données, aucun DDL. Sans ce rôle, le bloc ne fait rien.
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'kalivigie_app') then
    grant usage on schema public to kalivigie_app;
    grant select, insert, update, delete on all tables in schema public to kalivigie_app;
    grant usage, select on all sequences in schema public to kalivigie_app;
    -- Tables et séquences créées plus tard par le propriétaire (migrations suivantes)
    alter default privileges in schema public grant select, insert, update, delete on tables to kalivigie_app;
    alter default privileges in schema public grant usage, select on sequences to kalivigie_app;
  end if;
end
$$;
