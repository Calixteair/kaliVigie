-- P4 : suivi de l'évolution des sujets, fiabilité, importance, synthèse et relecture.

-- Groupe ou propriétaire de la source (France Médias Monde...) : deux sources d'un même groupe
-- ne comptent pas comme indépendantes. Renseigné par la synchronisation des packs.
alter table sources add column groupe text;
comment on column sources.groupe is 'Groupe ou propriétaire déclaré dans le pack (indépendance des sources)';

-- Tri « nouveau ou redite » en attente : apporte IS NULL
create index sujet_articles_a_trier_idx on sujet_articles (sujet_id) where apporte is null;
alter table sujet_articles add column tri_echecs smallint not null default 0;
comment on column sujet_articles.tri_echecs is 'Échecs du tri LLM ; au bout de 3, apporte = false, apport = ''tri impossible''';

-- État de la relecture anti-biais : jamais confondre « non relu » et « relu sans problème »
create type statut_relecture as enum ('non_tire', 'ok', 'probleme', 'echec');

alter table sujets
  add column nb_sources_independantes int     not null default 0,
  add column contradiction            boolean not null default false,
  add column fidelite_controlee       boolean not null default false,
  add column phrases_retirees         int     not null default 0,
  add column relu_le                  timestamptz,
  add column relecture_statut         statut_relecture,
  add column relecture_echecs         smallint not null default 0,
  add column relecture_detail         text,
  add column resume_tente_le          timestamptz,
  add column resume_echecs            smallint not null default 0,
  add column evalue_le                timestamptz;
comment on column sujets.relecture_statut is 'Résultat de la dernière relecture (NULL = jamais relu)';
comment on column sujets.relecture_detail is 'Phrase du relecteur (sans URL, 200 caractères), jamais affichée telle quelle : l''avertissement vient d''un gabarit';
comment on column sujets.resume_tente_le  is 'Dernière tentative de résumé (éligibilité) ; resume_le = dernier résumé réellement écrit';
comment on column sujets.resume_echecs    is 'Échecs de résumé consécutifs ; au-delà de 3, le sujet attend du nouveau';
comment on column sujets.nb_sources_independantes is 'Sources distinctes par groupe (ou par domaine si pas de groupe)';
comment on column sujets.contradiction            is 'Le dernier résumé signale des sources contradictoires';
comment on column sujets.fidelite_controlee       is 'Le juge de fidélité a contrôlé le dernier résumé';
comment on column sujets.phrases_retirees         is 'Phrases retirées du dernier résumé (citation absente ou infidèle)';
comment on column sujets.relu_le                  is 'Dernière relecture anti-biais';
comment on column sujets.evalue_le                is 'Dernier calcul de fiabilité et d''importance';
