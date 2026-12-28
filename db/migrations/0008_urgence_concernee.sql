-- Urgence : un sujet n'est urgent que s'il concerne l'utilisateur (criticite.urgent() exige
-- désormais `concerne`, même pour une CVE critique).
--
-- Un sujet critique mais non concerné, évalué sous l'ancienne règle, garde `urgent_criticite`
-- vrai tant qu'il n'est pas réévalué. On le remet dans la file d'évaluation (`evalue_le` NULL) :
-- la prochaine passe de fiabilité recalcule son urgence avec la règle actuelle.
update sujets set evalue_le = null
where urgent_criticite and not coalesce(concerne, false);
