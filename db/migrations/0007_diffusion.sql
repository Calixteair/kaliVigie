-- P5 : diffusion (digest du matin, alertes immédiates). Réglages par utilisateur ; l'interface
-- (P6) les ajoutera aux réglages, en attendant on les pose en SQL.
alter table users
  add column digest_mail       boolean not null default true,
  add column digest_ntfy       boolean not null default false,
  add column ntfy_topic        text check (ntfy_topic ~ '^[A-Za-z0-9_-]{1,64}$'),
  add column alertes_urgentes  boolean not null default true,
  add column alertes_amorcees_le timestamptz;
comment on column users.digest_mail is 'Reçoit le digest du matin par mail (à users.email)';
comment on column users.digest_ntfy is 'Reçoit le digest du matin par ntfy (exige ntfy_topic)';
comment on column users.ntfy_topic is 'Topic ntfy de l''utilisateur ; NULL = pas de ntfy. Un topic est un secret : le choisir long et aléatoire';
comment on column users.alertes_urgentes is 'Reçoit une alerte immédiate quand un sujet visible devient urgent (ntfy si topic, sinon mail)';
comment on column users.alertes_amorcees_le is 'Première passe des alertes : les urgents antérieurs sont marqués notifiés sans envoi';
