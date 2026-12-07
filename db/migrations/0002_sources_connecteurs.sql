-- P1 : sources de type connecteur (API structurées) et état persistant du worker.

create type type_source as enum ('rss', 'connecteur');

alter table sources
  add column type       type_source not null default 'rss',
  add column connecteur text,
  add constraint sources_connecteur_coherent
    check ((type = 'connecteur') = (connecteur is not null));

comment on column sources.type       is 'rss : flux suivi par Miniflux ; connecteur : API lue directement par le worker';
comment on column sources.connecteur is 'Nom du connecteur du worker (cisa_kev, eurlex, jorf) quand type = connecteur';

-- Curseurs et petits états du worker (ex. dernier id d''entrée Miniflux ingéré, dernier passage d''un connecteur)
create table worker_state (
  cle    text primary key,
  valeur jsonb not null,
  maj_le timestamptz not null default now()
);
comment on table worker_state is 'État persistant du worker : curseurs d''ingestion, dates de dernier passage des connecteurs';

-- Langue déclarée de la source (renseignée par la synchronisation des packs), reprise sur ses articles
alter table sources add column langue text;
comment on column sources.langue is 'Langue déclarée de la source (code court, ex. fr, en) ; reprise par articles.langue à l''ingestion';

-- URL telle que publiée (affichage) ; articles.url reste la clé canonique de déduplication
alter table articles add column url_origine text;
comment on column articles.url_origine is 'URL d''origine, non canonisée, pour l''affichage ; articles.url sert à la déduplication';
