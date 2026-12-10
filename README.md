# Career Terminal

Veille quotidienne des offres (stages, off-cycle, graduate, VIE, junior) de **200 employeurs** de la finance de marché, de la gestion d’actifs et des matières premières. Elle tourne **sur GitHub, PC éteint**, gratuitement et sans aucun secret. Aucune candidature n’est envoyée automatiquement.

## Fonctionnement quotidien (cloud)

Chaque jour vers 06:30 (heure du Luxembourg ; GitHub peut décaler le départ), le workflow **Actions → Career Terminal** :

1. restaure l’état depuis la branche privée `etat` du dépôt ;
2. collecte les flux publics des employeurs automatiques de `coverage.csv`, les moins récemment collectés en premier, dans un budget de 22 min ;
3. surveille les pages officielles du radar (`radar.csv`) ;
4. génère le rapport Excel, le calendrier `.ics` et le résumé ;
5. sauvegarde l’état (bases compressées, contrôle d’intégrité) dans la branche `etat` ;
6. publie le **briefing du jour sous forme de ticket GitHub** (label `career-briefing`), que GitHub vous envoie par e-mail.

Le rapport du jour est téléchargeable depuis le lien du ticket (`rapport/Career_Terminal.xlsx` sur la branche `etat`). Un lancement manuel se fait avec **Actions → Career Terminal → Run workflow**.

**Coût : 0 €.** Le dépôt privé consomme les minutes incluses dans le compte GitHub gratuit (environ 25 à 35 min par jour). Le budget Actions à 0 $ avec arrêt empêche toute facturation : au pire, GitHub suspend l’exécution jusqu’au mois suivant. Aucune API payante ni IA n’est utilisée.

## Recevoir le briefing dans Gmail

Aucun mot de passe Gmail n’est stocké. Le ticket quotidien mentionne votre compte GitHub, qui vous notifie par e-mail :

1. [Paramètres des e-mails GitHub](https://github.com/settings/emails) : ajoutez et vérifiez votre adresse Gmail.
2. [Notifications GitHub](https://github.com/settings/notifications) : dans **Default notifications email**, choisissez cette adresse et cochez **Email** pour *Participating, @mentions and custom*. Vous pouvez la router vers Gmail pour ce dépôt seulement via **Custom routing**.
3. Facultatif : dans Gmail, un filtre sur `from:notifications@github.com "Career Terminal"` peut appliquer un libellé.

Le titre signale **PRIORITAIRE(S)** quand de nouvelles offres réunissent métier, lieu et contrat. Le briefing du dimanche ajoute les perspectives de la semaine. Le ticket de la veille est fermé automatiquement. GitHub vous écrit aussi en cas d’échec du workflow.

## Politique de collecte

- Seuls les connecteurs qui lisent le flux public d’offres par des requêtes HTTP simples sont automatiques (Workday, Greenhouse, SuccessFactors, Oracle, Lever, SmartRecruiters…).
- Sont exclus : navigateur automatisé, imitation d’empreinte TLS, user-agent de robot d’indexation, rejeu de cookies, rotation de sessions. `safe_jobfeed.py` désactive ces mécanismes à l’exécution, même si un connecteur tentait de les utiliser.
- Un refus d’accès (403/429) produit une erreur et n’est jamais contourné. Une collecte incomplète n’efface aucune offre connue.
- Goldman Sachs et BNP Paribas restent en veille manuelle (conditions d’utilisation, rotation de sessions). Pour eux, utilisez leurs alertes officielles et `state/import_officiel.csv`.
- La veille des pages respecte `robots.txt`, avec une seule requête par page et par jour.

`coverage.csv` liste les 222 employeurs suivis : les 87 de `companies.txt` (palier 1), complétés par des cibles Jobfeed par famille jusqu’à 200 employeurs automatiques (palier 2). La colonne `raison` explique chaque cas manuel. Pour régénérer après une modification de `companies.txt` : `python coverage.py --target 200`.

## VIE

Le site Business France ne publie ses offres que par une API protégée par jeton : elle n’est pas collectée, pour ne pas contourner cette protection. La couverture VIE repose donc sur :

1. les VIE publiés par les 200 employeurs sur leurs propres sites, regroupés dans l’onglet **VIE** ;
2. l’**alerte e-mail officielle** de [Mon Volontariat International](https://mon-vie-via.businessfrance.fr/) (compte gratuit, recherche enregistrée « finance / marchés ») ;
3. l’ajout manuel d’une offre retenue dans `state/import_officiel.csv` (`company` = Business France, `employer` = l’entreprise), dédoublonnée par identifiant et lien.

## Radar des ouvertures

- **Onglet RADAR** : pour chaque employeur et programme (Summer, Off-cycle, Graduate, Stage, VIE) et chaque cycle d’année, la première ouverture datée de façon fiable. Une date n’est retenue que si l’ATS la publie, ou si l’offre est apparue après l’inventaire initial. La projection pour le cycle suivant donne une **Estimation** si deux cycles concordent et un **Indicatif** si un seul cycle est connu. Aucune borne d’année n’est appliquée. Le radar s’enrichit chaque année.
- **Onglet VEILLE PAGES** : empreinte quotidienne des pages officielles de `radar.csv`, avec la date du dernier changement et les signaux « ouverture / fermeture ».
- **UPCOMING** et `Career_Terminal.ics` : dates sourcées, estimations et deadlines, avec rappels.

## Doublons

Chaque offre reçoit un identifiant canonique persistant (`state/jobs-canonical.db`) grâce aux alias : identifiant source, lien normalisé (sans paramètres de suivi) et référence officielle. Les sites « Campus » d’un même employeur sont fusionnés sous un seul nom. À chaque export, `duplicate_groups` vérifie qu’aucun identifiant ni lien n’apparaît deux fois. Le cas échéant, le workflow échoue et GitHub vous prévient. Une référence distincte reste un poste distinct.

## Trier les offres (poubelle, postulé, favori)

1. Ouvre `output\Career_Terminal.xlsx` (ou récupère le rapport du jour avec `synchroniser_cloud.cmd`).
2. Dans la colonne **Action** (colonne A), choisis `🗑 Poubelle`, `✅ Postulé`, `⭐ Favori`, `🚫 Masquer l’entreprise` ou `↩ Rétablir`.
3. Enregistre, ferme Excel, puis double-clique sur `trier_et_actualiser.cmd`.

Ton tri est écrit dans `decisions.csv` et envoyé dans le dépôt privé : le rapport cloud du lendemain l'applique aussi. Les offres jetées vont dans CORBEILLE, et les candidatures dans POSTULÉES. Leurs deadlines apparaissent sur l'accueil et dans l'e-mail. Les offres dont la deadline est passée quittent les onglets de travail, mais restent dans HISTORIQUE.

Onglets : 🔴 CIBLES (métier + lieu + niveau débutant), 🟠 PROCHES, 🟢 OUVERTS (autres métiers débutants), 🔎 DÉCOUVERTE (employeurs hors liste), VIE, DEADLINES, NOUVELLES. La colonne **Niveau** indique Stage, Alternance, VIE, Graduate ou Entry level. Les postes manager ou sénior ne sont jamais présentés. La pertinence va de ★ à ★★★★★, et « Pourquoi » explique la note.

Ta liste d'entreprises est dans `entreprises_perso.csv`, avec leur type, leurs métiers et leur site carrière. Pour en ajouter, ajoute une ligne puis lance `python coverage.py`.

## Utilisation sur le PC (facultative)

- **synchroniser_cloud.cmd** : récupère l’état cloud (après une sauvegarde datée de `state/` dans `..\Sauvegardes`), puis régénère le rapport avec votre classeur de contrôle.
- **export_windows.cmd** : régénère `output/Career_Terminal.xlsx` avec `Career_Terminal_Controle.xlsx` (favoris, critères, pondérations, suivi des candidatures, qui restent locaux).
- **pilot_windows.cmd** : lance la même collecte que le cloud depuis le PC.

Le classeur de contrôle, les notes et `import_officiel.csv` ne sont jamais envoyés sur GitHub. Le cloud utilise les critères de `config.json`. Pour y reporter vos critères sans les notes : `.venv\Scripts\python.exe terminal.py settings`, puis recopiez `output/config-cloud.json` dans `config.json`.

## Déploiement (une seule fois)

1. Poussez le code sur `main` (`git push -u origin main`). Git Credential Manager ouvre une connexion GitHub dans le navigateur.
2. Publiez l’état initial : `.venv\Scripts\python.exe sync_local.py --publish` crée la branche `etat` à partir de vos bases locales (colonnes publiques, sans descriptions).
3. Vérifiez [Budgets and alerts](https://github.com/settings/billing/budgets) : budget Actions à 0 $ avec **Stop usage**.
4. Lancez **Actions → Career Terminal → Run workflow** une première fois.

## Tests

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Les tests couvrent la politique de collecte et les garde-fous, la planification et le budget du scan, la sauvegarde avec refus de toute perte de données, le radar (sans limite d’année), la veille des pages, l’absence de doublons entre exécutions et entre sites Campus, le briefing, l’import officiel, le classeur de contrôle et le calendrier.

## Crédits

[Jobfeed](https://github.com/mcs0002/jobfeed), sous licence MIT, commit `743c86eecd9ee1f1cab31482451ee743be54ea58`. `vendor/jobfeed/` n’en reprend que la partie collecte (voir `PROVENANCE.txt`). Le module de candidature automatique et l’interface web ne sont pas inclus. Voir [ROADMAP.md](ROADMAP.md) et [CHANGELOG.md](CHANGELOG.md).

## Le site (GitHub Pages)

Adresse : `https://<compte>.github.io/Career-Terminal/` — mis à jour après chaque scan quotidien.

Pages : **Dashboard** (à faire aujourd'hui), **Opportunités** (Cibles / Proches / Ouverts / Nouvelles / Découverte / VIE / Deadlines, recherche avec `/`),
**Mes candidatures** (statut, date, prochaine action, relance, contact, note), **Favoris**, **Radar** (7 / 30 / 60 / 90 jours),
**Entreprises** (liens carrière, nombre d'offres, état de surveillance) et **Technique** (santé des sources).

Boutons sur chaque offre : ✓ Postulé · ☆ Favori · ✕ Masquer · ↗ Ouvrir. Sélection multiple par cases à cocher, « Annuler » (ou Ctrl+Z).
Les clics s'appliquent tout de suite dans le navigateur. Pour les garder partout, clique sur **Enregistrer sur GitHub** puis « Create » :
le ticket pré-rempli est lu par le workflow « Enregistrer mes actions » (uniquement pour les tickets ouverts par le propriétaire du dépôt),
qui écrit `decisions.csv`, ferme le ticket et republie le site. Aucun jeton ni mot de passe dans le site.

`decisions.csv` est la seule source de vérité du suivi : le scanner ne l'écrit jamais (il travaille sur la branche `etat`).
Favori, masqué et statut de candidature coexistent. La colonne « Action » de l'Excel (trier.py) écrit dans le même fichier.

## Liens vers les offres

Chaque offre a un bouton **Postuler ↗** qui ouvre l'annonce officielle exacte dans un nouvel onglet (✓ = lien vérifié).
`links.py` reconstruit le lien officiel quand l'ATS publie un format public (SmartRecruiters, Workday myworkdaysite),
répare les adresses cassées par un titre « (w/m/d) », et repère les liens génériques (page carrière, liste de postes).
Après chaque scan, le cloud vérifie jusqu'à 1 500 liens (offres suivies, puis 🔴, 🟠, 🟢 ; revérifiés tous les 3 jours) :
404/410 ou renvoi vers une page générique = « Lien expiré » (l'offre sort des opportunités) ; 403/429/5xx = rien de prouvé.
Sans lien direct, le site, l'Excel et l'e-mail affichent « Lien direct indisponible » et un bouton **Site carrière**.
Aucun lien n'est inventé. Indicateur : page Technique du site.

## Sources supplémentaires

- **Zones préférées** (`config.json` → `zones`) : France, Belgique, Luxembourg, Suisse, Royaume-Uni, Pays-Bas, Allemagne,
  Canada, Hong Kong, Singapour, et New York / Chicago / Boston. C'est un bonus de pertinence : rien n'est exclu ailleurs.
- **Sites d'emploi publics** (`public_boards.py`) : Bundesagentur für Arbeit (Allemagne) et MyCareersFuture (Singapour),
  API publiques gratuites, recherches finance / débutants. Les cabinets de recrutement sont écartés, et une offre déjà
  publiée par l'employeur (même entreprise, intitulé proche, même ville) n'est jamais ajoutée en double.

## Semestres McGill et entreprises non suivies

- **Semestres** (`semesters.py`) : chaque offre est rangée dans Fall / Winter / Summer + année (saison ou mois dans le titre,
  date de début ; « Class of 2028 » est ignoré car c'est l'année de diplôme). Sinon « Temps plein » ou « À préciser ».
  Le semestre d'une candidature se corrige sur le site (colonne « Semestre »). Page **Semestres** du site, onglet
  **SEMESTRES** de l'Excel et section « Mes semestres » de l'e-mail : envoyées, tests, entretiens, offres, taux de réponse,
  état (✅ couvert / 🟡 en cours / 🔴 à couvrir) et conseil, calculés uniquement à partir de ton suivi.
- **Non suivies** : page Entreprises → « 🧭 Non suivies : à visiter toi-même » et onglet **NON SUIVIES** de l'Excel, avec
  le site carrière officiel (vérifié en ligne le 2026-12-10, sinon le site officiel de l'entreprise).
- L'Excel est régénéré chaque matin dans le cloud (lien « 📊 Rapport Excel » de l'e-mail), avec les mêmes données que le site.
- **Étape du refus** : quand une candidature passe en « Refusé », l'étape est préremplie d'après le statut précédent
  (au CV, après un test en ligne, après un 1er entretien, après l'entretien final) et reste modifiable. Une candidature
  « Postulé » sans réponse depuis plus de 30 jours compte comme un silence au CV. « Où ça bloque » (page Semestres,
  onglet SEMESTRES, e-mail) n'affiche un diagnostic qu'à partir de 3 réponses connues.
