-- Criticité opérationnelle : gravité (CVSS, exploitation) × exposition (inventaire de l'utilisateur).

-- Produits que l'utilisateur exploite. user_id NULL : inventaire global de l'instance (V0).
create table inventaire (
  id        bigint generated always as identity primary key,
  user_id   bigint references users(id) on delete cascade,
  produit   text   not null check (btrim(produit) <> ''),
  alias     text[] not null default '{}',
  ajoute_le timestamptz not null default now()
);
create unique index inventaire_produit_uniq on inventaire (coalesce(user_id, 0), lower(produit));
comment on table inventaire is 'Produits suivis par l''utilisateur (user_id NULL : inventaire global de l''instance)';
comment on column inventaire.alias is 'Autres noms du produit, comparés en mots entiers sans casse ni accents';

-- Ce que l'on sait d'une CVE : score NVD, présence au catalogue KEV, usage par un rançongiciel.
create table cve_infos (
  cve         text primary key,
  cvss        real check (cvss between 0 and 10),
  vecteur     text,
  kev         boolean not null default false,
  rancongiciel boolean not null default false,
  nvd_le      timestamptz,
  nvd_echecs  integer not null default 0,
  nvd_tente_le timestamptz,
  maj_le      timestamptz
);
comment on column cve_infos.cvss   is 'Score CVSS de base NVD (v4.0, sinon v3.1, sinon v3.0) ; NULL si NVD n''en publie pas';
comment on column cve_infos.nvd_le is 'Dernière interrogation réussie de NVD (NULL : jamais) ; relue après 12 h tant que cvss est NULL, après 7 jours sinon';
comment on column cve_infos.nvd_echecs is 'Échecs de lecture NVD consécutifs ; espacent les nouveaux essais (1 h, 6 h, 24 h, puis 7 jours)';
comment on column cve_infos.nvd_tente_le is 'Dernier essai de lecture NVD, réussi ou non';
comment on column cve_infos.kev    is 'La CVE figure au catalogue CISA KEV (exploitation active)';
comment on column cve_infos.rancongiciel is 'KEV : knownRansomwareCampaignUse = Known';

alter table sujets
  add column criticite        text check (criticite in ('critique', 'elevee', 'moyenne', 'faible')),
  add column concerne         boolean not null default false,
  add column urgent_criticite boolean not null default false,
  add column criticite_raisons jsonb not null default '[]';
comment on column sujets.criticite is 'Gravité du sujet (maximum sur ses CVE) ; NULL sans CVSS ni KEV';
comment on column sujets.concerne  is 'Un produit de l''inventaire apparaît dans les entités ou les titres du sujet';
comment on column sujets.urgent_criticite is 'Urgence calculée par la règle gravité × exposition (docs/p4-contrat.md) ; s''ajoute à sujet_articles.urgent (LLM)';
comment on column sujets.criticite_raisons is 'Raisons lisibles de la gravité et de l''exposition, séparées de fiabilite_raisons';

-- Marqueur de réévaluation : worker_state['inventaire_maj_le'].maj_le est posé quand une ligne de
-- l'inventaire change vraiment (ajout, retrait, modification du produit ou des alias). Un trigger
-- plutôt que le code du worker : la P6 écrira directement dans la table. Les sujets à CVE dont
-- evalue_le est antérieur au marqueur sont réévalués (fiabilite._sujets_a_evaluer).
create function inventaire_marquer() returns trigger language plpgsql as $$
begin
  insert into worker_state (cle, valeur, maj_le) values ('inventaire_maj_le', '{}', clock_timestamp())
  on conflict (cle) do update set maj_le = clock_timestamp();
  return null;
end $$;
create trigger inventaire_marquer_ajout_retrait after insert or delete on inventaire
  for each row execute function inventaire_marquer();
create trigger inventaire_marquer_modification after update on inventaire
  for each row when (old.* is distinct from new.*) execute function inventaire_marquer();

-- Ancienne règle : tout ajout au catalogue KEV était urgent. L'urgence vient désormais de la
-- criticité ; on efface l'ancien drapeau et on fait réévaluer les sujets concernés.
update sujet_articles sa set urgent = false
  from articles a join sources s on s.id = a.source_id
  where a.id = sa.article_id and s.connecteur = 'cisa_kev' and sa.urgent;
update sujets set evalue_le = null
  where id in (select sa.sujet_id from sujet_articles sa
               join articles a on a.id = sa.article_id join sources s on s.id = a.source_id
               where s.connecteur = 'cisa_kev');
