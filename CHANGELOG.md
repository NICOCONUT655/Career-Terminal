# Changelog

## 2026-12-10 — Étape du refus et « où ça bloque »

- Nouveau champ `etape_refus` (prérempli, modifiable) ; entonnoir envoyées → test/entretien → entretien → offre ;
  diagnostic CV / tests / entretiens sur le site, dans l'Excel et dans l'e-mail.

## 2026-12-10 — Semestres McGill, entreprises non suivies

- Détection du semestre visé par chaque offre ; bilan par semestre (site, Excel, e-mail) ; semestre modifiable.
- 112 employeurs des zones préférées sans flux automatique ajoutés avec leur site carrière vérifié ;
  page « Non suivies » sur le site et onglet NON SUIVIES (ex-ALERTES OFFICIELLES) placé en tête de l'Excel.
- Les offres des sites d'emploi publics apparaissent aussi dans l'Excel (onglet DÉCOUVERTE).

## 2026-12-10 — Plus de sources, zones préférées

- 30 flux employeurs officiels ajoutés (Canada, Singapour, Hong Kong, Suisse, Chicago, Boston…) : OMERS, Desjardins, Sun Life,
  HOOPP, BCI, OPTrust, IMCO, TMX, Intact, CI Financial, DBS, OCBC, UOB, HKEX, AIA, Julius Baer, Northern Trust, Guggenheim,
  Arrowstreet, Gelber, Grasshopper, Swissquote, Murex…
- Sites d'emploi publics : Bundesagentur für Arbeit, MyCareersFuture ; dédoublonnage approximatif contre les sites employeurs.
- Zones préférées = bonus de pertinence (aucune exclusion). Collecte quotidienne portée à 30 minutes.

## 2026-12-10 — Liens directs vers les offres

- Bouton « Postuler ↗ » (nouvel onglet) sur le site ; « Postuler ↗ » dans l'Excel ; liens directs dans l'e-mail.
- Audit des 21 223 liens : 300 SmartRecruiters (adresse API) et 116 Baird / Perella Weinberg (myworkdaysite sans employeur)
  reconstruits au format public officiel ; 25 Uniper réparés (« (w/m/d) ») ; liens génériques repérés.
- Vérification quotidienne en ligne (link_state.json) : vérifié / expiré ; « Lien direct indisponible » + « Site carrière » sinon.
- Page Entreprises : site carrière, stages & étudiants, graduate programmes séparés. Indicateur de liens vérifiés (Technique).

## 2026-12-10 — V2 : site, boutons, suivi de candidatures

- Site statique GitHub Pages (Dashboard, Opportunités, Mes candidatures, Favoris, Radar, Entreprises, Technique), mêmes données que l'Excel.
- Boutons ✓ ☆ ✕ ↗ partout, annulation, sélection multiple ; enregistrement par ticket GitHub pré-rempli traité par un workflow réservé au propriétaire.
- decisions.csv : nouveau format (favori, masqué, statut À postuler → Retiré, date, prochaine action, relance, contact, note), ancien format toujours lu.
- Postes identiques chez un même employeur regroupés « ×N » à l'affichage, sans fusion (numéros officiels distincts conservés).
- Fusion des doublons créés par un renommage d'employeur (redirections conservées).
- Test de persistance : actions → rescan → régénération site + Excel.

## 2026-12-10 — tri, rapport lisible, 423 employeurs

- Rapport Excel refondu : accueil avec tuiles et liens, colonnes Entreprise (icône de famille), Poste, Niveau, Lieu (ville unifiée et drapeau), Catégorie, Pertinence (étoiles) et lien « Ouvrir ↗ ». Les tableaux sont filtrables et les ID masqués. Les onglets techniques sont gris et placés en fin de classeur.
- Tri dans la colonne Action (poubelle, postulé, favori, masquer l'entreprise) et enregistrement par `trier_et_actualiser.cmd`. Le fichier `decisions.csv` est partagé avec le cloud. Nouveaux onglets POSTULÉES, FAVORIS, CORBEILLE, OUVERTS et DÉCOUVERTE.
- Pertinence sur 0–100 en 4 niveaux. Les postes manager ou sénior sont exclus des onglets de travail et l'année doit correspondre à la diplomation 2028. Les deadlines passées sont retirées des onglets de travail.
- Ajout de la liste personnelle (135 entreprises, `entreprises_perso.csv`), de CDPQ et de 6 nouveaux flux Workday (U.S. Bancorp, Capital One, Lloyd's, Hiscox, Howden, Airbus). Palier Découverte avec tous les autres employeurs éligibles de Jobfeed, soit 423 employeurs en collecte automatique.
- E-mail : top 10 des nouvelles cibles, deadlines de tes candidatures et favoris, sources en panne depuis 3 jours ou plus, récapitulatif du dimanche.
- Instantané hebdomadaire de l'état (8 semaines) et rappel trimestriel si Jobfeed évolue en amont (mise à jour jamais automatique).
- 39 tests.

## 2026-12-10 — mise en service cloud

- Déploiement sans secret : branche `etat` (bases compressées, contrôle d’intégrité, refus de toute baisse du nombre d’offres canoniques), workflow quotidien avec un budget de collecte de 22 min.
- Scan cloud de 200 employeurs automatiques (`coverage.csv`, 222 suivis) avec `safe_jobfeed.py` : imitation TLS, navigateur, curl, enrichissement, LLM et alertes amont désactivés. Goldman Sachs et BNP Paribas restent manuels.
- Briefing quotidien sous forme de ticket GitHub notifié par e-mail : prioritaires, deadlines, radar, perspectives du dimanche. Aucun mot de passe Gmail requis.
- Radar : ouvertures observées par programme et par cycle, projections sans limite d’année, veille quotidienne des pages officielles (robots.txt respecté) et estimations ajoutées au calendrier.
- VIE : l’API Business France exige un jeton et n’est donc pas collectée. Les VIE viennent des sites employeurs, de l’alerte officielle et de l’import.
- Contrôle de doublons à chaque export et fusion des sites Campus. Répétition à blanc : 10 777 offres, 220 correspondances, 0 doublon.
- `sync_local.py` et `synchroniser_cloud.cmd` pour récupérer l’état cloud sur le PC, avec une sauvegarde datée préalable. Copie partielle de Jobfeed dans `vendor/`, sans le module de candidature.
- 34 tests. Sauvegarde complète des données d’avant reprise dans `..\Sauvegardes\2026-12-10_avant_reprise`.

## 2026-12-09 — données canoniques et préparation du cloud

- Sauvegarde SQLite vérifiée avec 1 787 lignes préservées.
- Rapprochement persistant entre sources, liens normalisés, références reconnues et alias. Les titres similaires à référence distincte sont conservés.
- Classeur modifiable de contrôle, suivi de candidatures et contrôles manuels datés, rapport avec 35 correspondances, vues par état et graphique.
- Import local de liens officiels, catalogue de 87 cibles, premier radar sourcé et export calendrier ICS.
- Workflow GitHub privé préparé, sauvegarde filtrée, aperçu Gmail et réservation avant envoi facultatif.

## 2026-12-09 — stabilisation du pilote Windows

- Vérification du schéma `seen_jobs`, des arguments CLI de Jobfeed, de son journal et de l'intégrité de la base.
- Progression de scan toutes les 15 secondes, journal conservé entre exécutions et lecture du bilan Jobfeed, y compris quand une erreur interne laisse un code de retour à zéro.
- Verrou SQLite distinct pour les nouvelles exécutions de Career Terminal et arrêt de l'arbre de processus au timeout.
- Collecte réseau désactivée pour les sources dont l'accès automatisé reste à valider. Le connecteur BNP Paribas qui change de session après des HTTP 403 est exclu.
- Premier rapport généré sur les données du pilote, avec dates Excel, états source et onglet VIE issu des titres archivés.
