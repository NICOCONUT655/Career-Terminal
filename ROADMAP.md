# Feuille de route

| Phase | État | Critère de validation |
| --- | --- | --- |
| 1 — Diagnostic | Terminé | Le journal et SQLite confirment 973 annonces pour J.P. Morgan, 417 pour HSBC et 397 pour Goldman Sachs. Le journal s'arrête pendant BNP Paribas. Société Générale n'apparaît pas. |
| 2 — Scan pilote | Progression, couverture et erreurs distinctes. Import officiel local disponible. | Valider une source automatisée autorisée ou un flux d’alertes réel pour chaque banque. |
| 3 — SQLite et Excel | Vérifiés sur 1 787 offres, 35 correspondances selon les trois critères. | Vérifier les liens et l’éligibilité des offres prioritaires sur leurs fiches. |
| 4 — Configuration | Classeur de contrôle permanent, export des critères cloud. | Valider le transfert des critères sur le premier vrai déploiement. |
| 5 — Historique et candidatures | SQLite canonique, alias, historique observé et suivi Excel local. | Tester une fusion sur des données de deux flux réels et examiner les rapprochements ambigus. |
| 6 — GitHub Actions | Workflow quotidien, état sur la branche `etat`, aucun secret. | Premier lancement réel après le push. |
| 7 — Gmail | Ticket GitHub quotidien notifié par e-mail, priorités et perspectives du dimanche. | Vérifier la réception dans Gmail. Lecture automatique des alertes : non prévue (elle exigerait un secret). |
| 8 — Radar et calendrier | Ouvertures observées, projections sans limite d’année, veille des pages, ICS. | Les estimations se fiabilisent à chaque cycle observé. |
| 9 — VIE et sources alternatives | VIE des sites employeurs, alerte officielle Business France et import. | API Business France à jeton : non collectée. |
| 10 — Couverture | 200 employeurs automatiques, 22 manuels, rotation par ancienneté de collecte. | Suivre les sources en erreur dans SYSTEM HEALTH. |
| 11 — Finition | Documentation initiale actualisée. | Valider les usages Windows, cloud et Excel avant mise en service. |

## Audit des sources techniques

Les dépôts ci-dessous sont accessibles. Jobfeed est le seul exécuté dans le pilote. Les autres ont fait l'objet d'une lecture documentaire.

| Projet | Licence indiquée | Piste |
| --- | --- | --- |
| [Jobfeed](https://github.com/mcs0002/jobfeed) | MIT | Adaptateurs ATS, schéma et journal. Le timeout interne de BNP est de 1 200 s et la durée de collecte observée par l'amont est d'environ 960 s, au-delà de la limite initiale de 900 s. Cela explique le risque de dépassement, l'issue de l'exécution locale reste inconnue. |
| [Job Monitor](https://github.com/capy-zhiao/Job_Monitor) | Non identifiée | Organisation des workflows périodiques. |
| [job-tracker](https://github.com/MarcChen/job-tracker) | Apache-2.0 | Documentation de la veille VIE et des contraintes de l'interface. |
| [changedetection.io](https://github.com/dgtlmoon/changedetection.io) | Apache-2.0 | Surveillance ciblée des changements de page. |
| [jobseek](https://github.com/colophon-group/jobseek) | MIT pour le code, CC BY-NC 4.0 pour les données d'offres | Détection des ATS et usage des données selon leurs conditions. |
| [ats-scrapers](https://github.com/kalil0321/ats-scrapers) | MIT pour le code | Inventaire ATS et schéma de normalisation. |
| [job-crawler](https://github.com/felenko/job-crawler) | Non identifiée | Stratégies de collecte et fallback navigateur. |
| [ATS Job Boards Reference](https://github.com/gubidonius/ats-job-boards-reference) | MIT pour le code | Pièges de pagination et de champs pour quatre ATS. |
