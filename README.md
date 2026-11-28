# ALLURE — ton carnet running

Remplaçant personnel de Strava, hébergé chez toi. Les sorties exportées par Health Sync (Samsung Health → Google Drive) sont synchronisées avec `rclone`, normalisées en JSON, puis assemblées dans un dashboard autonome (un seul fichier HTML) servi sur le LAN. Un agent peut aussi interroger les résumés JSON (`today`, `week`, `month`, `last`).

Le dépôt ne contient aucun export sportif réel ni donnée personnelle.

## Ce que fait le dashboard

- **Accueil** : semaine en cours avec objectif hebdo (anneau), dernière sortie avec vignette du tracé, indicateurs de période avec comparaison à la période précédente, volume hebdomadaire et moyenne 4 semaines, forme / fatigue / fraîcheur (charge d'entraînement TRIMP, modèle condition 42 j – fatigue 7 j), ratio aigu/chronique, calendrier d'assiduité, distribution des distances, observations factuelles (règle des 10 %, part de temps facile, cadence, efficacité aérobie, dérive cardiaque, jours sans courir).
- **Progression** : allure par sortie et médianes mensuelles, efficacité aérobie (m/min par bpm), temps par zone cardiaque par semaine, cadence, bilan mois par mois, habitudes (jour × moment).
- **Sorties** : liste filtrable (texte, type, tri), vignettes de tracé, badges de record.
- **Détail d'une sortie** : carte OpenStreetMap (Leaflet) avec tracé coloré par allure, bornes kilométriques et curseur synchronisé ; courbes allure / FC / altitude / cadence survolables ; splits au kilomètre (temps, allure, allure ajustée à la pente, FC, cadence, D+/D−) et tours de la montre ; meilleurs efforts de la sortie (400 m → marathon) comparés aux records ; zones cardiaques ; analyse (split négatif, régularité, dérive cardiaque, comparaison aux sorties similaires, foulée) ; navigation précédente / suivante.
- **Programme** : plan de régularité sur 8 semaines, deux footings faciles au départ puis trois avec semaine allégée ; séances modifiables, validables ou associables aux sorties Health / Watchletic. Programme stocké dans le navigateur, exportable/importable en JSON.
- **Records** : meilleurs temps par distance (segments continus trouvés dans chaque sortie), prédictions de course (Riegel), VO₂max estimée (Daniels & Gilbert), évolution du meilleur 5 km et record en cours, jalons.
- **Réglages** : profil (FC max, FC repos, FC seuil, méthode de zones, objectif hebdo), zones calculées, chaussures avec kilométrage, audit des fichiers importés et état de la synchronisation. Les réglages saisis dans le navigateur sont stockés localement (`localStorage`) et prennent le pas sur `athlete.json`.

Thème sombre / clair automatique (bouton pour forcer), mise en page mobile avec barre d'onglets, tooltips tactiles. Sans accès Internet côté navigateur, la carte est remplacée par le tracé SVG ; tout le reste fonctionne hors ligne.

Les métriques dérivées sont nommées comme des estimations dans l'interface : allure ajustée (coût énergétique de Minetti), charge (TRIMP de Banister ; durée seule si pas de FC), prédictions (Riegel), VO₂max (Daniels & Gilbert). Les champs absents des fichiers restent absents.

## Ajouts de novembre 2026

- **Regroupement des exports** : les fichiers de même nom (`.fit/.tcx/.gpx/.kml`) forment une seule sortie, et un export est comparé à tous les membres du groupe (Health Sync produit parfois un FIT à distance doublée). Quand le FIT n'a pas de GPS, le tracé d'un autre export de la sortie est reporté par interpolation temporelle puis la sortie est ré-analysée.
- **CSV de santé** : ils ne sont plus lus comme des activités. `bin/health.py` les agrège par jour dans `data/health/daily.json` (sommeil et phases, FC pendant le sommeil, pas, calories, VO₂max montre, SpO₂, poids). Une nuit est rattachée au jour du réveil.
- **Météo** : `bin/weather.py` interroge Open-Meteo (position arrondie à ~1 km, date) et met en cache `data/weather/<id>.json`. Jamais bloquant.
- **Marche** : `marche_secondes` / `marche_segments` (cadence < 140 pas/min et vitesse < 2,2 m/s pendant au moins 20 s).
- **Réglages côté serveur** : profil, objectif de course, programme et ressentis (type de séance, effort perçu, note) sont enregistrés dans `state/user/*.json` via `GET /api/state` et `PUT /api/state/<profil|programme|annotations>` (mêmes contrôles d'origine que `/api/update`). `athlete.json` reste la base, `state/user/profil.json` la surcharge.
- **Automatisation** : `running-dashboard-sync.timer` lance `running.sh dashboard` toutes les 30 minutes en journée ; un verrou (`state/.running.lock`) empêche deux mises à jour simultanées. Le bouton « Mettre à jour » appelle le worker systemd socket-activé `running-garmin-sync@.service` via `/run/running-garmin-sync.sock`, puis lance l'analyse ALLURE sans relancer Health Sync. `bin/garmin_sync.py` télécharge les 20 dernières sorties Garmin en parcourant jusqu'à 500 activités de type course en TCX sous `data/raw/garmin/`, identifiées par leur ID Garmin (relances sans doublons). Le worker appelle ensuite le serveur MCP Garmin configuré avec le magasin de jetons du profil et `get_sleep_summary_range` : il met en cache 28 jours de sommeil dans `data/raw/garmin/sleep/` et rafraîchit les deux nuits les plus récentes à chaque mise à jour. `bin/health.py` fusionne ces résumés dans le schéma journalier existant (Garmin prioritaire pour le sommeil, sans remplacer les autres mesures Health Sync) ; les profils Maxence et Anaïs gardent leurs répertoires et magasins de jetons séparés. Les chemins configurés pour le worker sont `/home/dietpi/.local/share/garmin-mcp/maxence` et `/home/dietpi/.local/share/garmin-mcp/wife` (Anaïs) ; seuls ces répertoires protégés servent aux appels MCP, aucun contenu de jeton n'est copié sous ALLURE. `running.sh notify` écrit un message quand une nouvelle sortie arrive (utilisé par une tâche planifiée de l'agent), `running.sh health` résume les 14 derniers jours.
- **Purge Google Drive suspendue** : `cleanup_drive.py` n'est plus appelé avec `--apply` ; `running.sh cleanup` reste une simulation.

## Profils

`profiles.json` déclare les profils et celui par défaut, dont les données restent à la racine. Les autres vivent dans `profiles/<profil>/` (mêmes sous-dossiers : `data/`, `state/`, `athlete.json`, `dashboard.html`) et n'ont pas de synchro Google Drive : leurs fichiers arrivent par `running.sh -p <profil> import <fichier>…` (`.fit`, `.tcx`, `.gpx`, éventuellement `.gz` ou `.zip`, dont l'export complet de Strava ; doublons ignorés). Tous les verbes acceptent `-p <profil>`. Le serveur sert le profil demandé par `?p=<profil>` (mémorisé dans un cookie) ; les appels `/api/state` et `/api/update` portent le même paramètre. Il n'y a pas de contrôle d'accès entre profils.

## Arborescence

```
running.sh                 point d'entrée (sync, parse, build, dashboard, today, week, month, last, status, check)
bin/sync.sh                rclone copy depuis le dossier Health Sync (jamais de suppression)
bin/parse.py               FIT/TCX/GPX/KML/CSV → data/activities/*.json (analyse à pleine résolution, flux compacts)
bin/build_dashboard.py     dashboard/ + activités + athlete.json + état → dashboard.html (fichier unique)
bin/report.py              résumés JSON pour l'agent / la ligne de commande
bin/serve_dashboard.py     serveur HTTP local (Basic auth, bouton « Mettre à jour » via socket Unix)
bin/check.py               diagnostics (accès Drive, synchro, fichiers récents, erreurs)
dashboard/                 sources du dashboard : index.html, style.css, app.js (vanilla JS, SVG, Leaflet optionnel)
athlete.example.json       modèle de profil → copier en athlete.json (ignoré par Git)
deploy/                    exemples systemd (serveur, déclencheur de mise à jour)
tools/                     générateur de données synthétiques et test de bout en bout
running-job.json           consignes pour l'agent qui résume les sorties
```

## Installation

1. Python 3, `rclone` et un remote en lecture seule vers le dossier d'exports Health Sync.
2. Environnement :

   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   cp running.env.example running.env       # remote rclone et dossiers
   cp athlete.example.json athlete.json     # optionnel : FC max, objectif hebdo, chaussures…
   ```

3. `./running.sh dashboard` synchronise, analyse et génère `dashboard.html`. `./running.sh build` refait l'analyse et le dashboard sans synchroniser.
4. Servir : `bin/serve_dashboard.py` (voir `deploy/` pour systemd). L’authentification utilisateur est assurée par le reverse proxy HTTPS. Le backend écoute sur `192.168.1.22:8092` et n’accepte que les connexions venant du proxy (`192.168.1.21`) ; ne l’expose pas directement. Le bouton de mise à jour vérifie l’origine HTTPS publique.

## Profil athlète (`athlete.json`)

Tout est optionnel. Sans FC max, le dashboard l'estime (formule par l'âge si l'année de naissance est connue, sinon maximum observé dans les sorties) et l'indique comme telle. Méthodes de zones : `fc_max` (% FC max), `karvonen` (réserve cardiaque, demande FC repos), `seuil` (% FC seuil). `parse.py` lit aussi ce fichier pour remplir `temps_zones_fc_secondes` dans les JSON destinés à l'agent.

## Données produites

Un JSON par activité dans `data/activities/` : champs historiques (`date_debut`, `type`, `distance_metres`, `duree_secondes`, `allure_moyenne_sec_km`, `splits_km`, `denivele_*`, `fc_*`, `cadence_moyenne_pas_min`, `formats_associes`) plus `allure_ajustee_sec_km`, `duree_mouvement_secondes`, `meilleurs_efforts`, `tours`, `fc_histogramme`, `derive_cardiaque_pct`, `facteur_efficacite`, `variabilite_allure_pct`, `split_negatif`, `longueur_foulee_m`, `calories_kcal`, `bbox`, `flux` (≤ 420 points : temps, distance, lat/lon, altitude lissée, FC, cadence, allure, pente), `fichiers_sources`, `course`.

Règles de qualité : les exports d'une même sortie (FIT + TCX + GPX…) sont regroupés (même famille d'activité, départs à moins de 10 min, distances cohérentes) avec priorité FIT > TCX > GPX > KML > CSV, les champs manquants du format prioritaire étant complétés par les autres. La cadence est ramenée en pas/min quand la montre fournit des foulées/min. Le dénivelé vient de la montre s'il est présent, sinon il est calculé sur l'altitude lissée avec une bande morte de 3 m. Un fichier illisible est consigné dans `state/errors.json` sans bloquer les autres.

## Confidentialité

`data/`, `state/`, `running.env`, `athlete.json`, `.venv/` et `dashboard.html` sont ignorés par Git. Le dashboard généré embarque toutes les activités, tracés GPS compris : ne pas le publier. Le navigateur charge Leaflet et les tuiles OpenStreetMap depuis Internet ; seules les tuiles demandées (zone du tracé) transitent, jamais le tracé lui-même.

## Tests sans données réelles

```sh
.venv/bin/pip install fit-tool
python tools/gen_synthetic.py /tmp/allure-demo/raw                       # ~60 sorties synthétiques
RAW_DIR=/tmp/allure-demo/raw ACTIVITIES_DIR=/tmp/allure-demo/act STATE_DIR=/tmp/allure-demo/state \
  .venv/bin/python bin/parse.py
ACTIVITIES_DIR=/tmp/allure-demo/act STATE_DIR=/tmp/allure-demo/state DASHBOARD_OUT=/tmp/allure-demo/dashboard.html \
  .venv/bin/python bin/build_dashboard.py
(cd /tmp/allure-demo && python3 -m http.server 8099 --bind 127.0.0.1)
npm i puppeteer-core && node tools/e2e_test.js all                        # erreurs JS, débordements, interactions, captures
```

## Dépendances

`fitparse` et `gpxpy` (épinglés dans `requirements.txt`) ; `rclone` installé séparément. Aucune dépendance côté navigateur hormis Leaflet, chargé depuis un CDN et facultatif.

Aucune licence n'est déclarée ; tous droits réservés par défaut.
