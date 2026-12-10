-- P2 : analyse locale et regroupement des articles en sujets.

-- Articles : date d'analyse (embedding + entités + rattachement) ; NULL = à analyser
alter table articles add column analyse_le timestamptz;
create index articles_a_analyser_idx on articles (id) where analyse_le is null;
comment on column articles.analyse_le is 'Date de l''analyse locale (embedding, entités, regroupement) ; NULL = en attente';

-- Articles : modèle d'embeddings (un autre modèle impose de recalculer), échecs d'analyse consécutifs
alter table articles
  add column embedding_modele text,
  add column analyse_echecs   smallint not null default 0;
comment on column articles.embedding_modele is 'Modèle qui a produit l''embedding ; seuls ceux du modèle courant sont réutilisés';
comment on column articles.analyse_echecs   is 'Échecs d''analyse ; au bout de 3 l''article est marqué analysé avec le statut erreur';

-- Article abandonné après des échecs répétés (ne bloque plus la file d'analyse)
-- (PostgreSQL 12+ : permis en transaction tant que la valeur n'y est pas utilisée)
alter type statut_article add value 'erreur';

-- Sujets : compteur pour la moyenne glissante du centroïde, date du dernier article rattaché
alter table sujets
  add column nb_articles            int not null default 0,
  add column premiere_activite_le   timestamptz not null default now(),
  add column derniere_activite_le   timestamptz not null default now();
create index sujets_activite_idx on sujets (etat, derniere_activite_le);
comment on column sujets.nb_articles          is 'Nombre d''articles rattachés (moyenne glissante du centroïde)';
comment on column sujets.premiere_activite_le is 'Date de l''article le plus ancien rattaché : la fenêtre de rattachement est bornée des deux côtés';
comment on column sujets.derniere_activite_le is 'Date de l''article le plus récent rattaché (date de référence de l''article, pas l''heure du traitement) (à distinguer de dernier_nouveau_le, fixé en P4 quand un article apporte du nouveau)';

-- Entités fortes d'un sujet (CVE, CELEX, NOR, motifs des packs) : rattachement direct d'un article qui en partage une
create table sujet_entites (
  sujet_id bigint not null references sujets(id) on delete cascade,
  type     text   not null,
  valeur   text   not null,
  primary key (sujet_id, type, valeur)
);
create index sujet_entites_valeur_idx on sujet_entites (type, valeur);
comment on table sujet_entites is 'Identifiants forts portés par un sujet, pour rattacher les articles qui les citent';
