# ALLURE — ton atelier running

Version portable et expurgée du module running pour Hermes/DietPi. Le dépôt contient le code de synchronisation, de parsing, de résumé, le modèle du dashboard et des exemples de configuration système. Il ne contient aucun export sportif réel.

## Confidentialité et exclusions

- `data/`, `state/`, `running.env`, `.venv/` et `dashboard.html` sont ignorés par Git.
- Le dashboard généré embarque les activités parsées : ne pas le publier ni retirer son exclusion.
- Les exports FIT/TCX/GPX/KML/CSV, les fichiers d’authentification, jetons rclone et secrets restent sur l’hôte.
- Aucun nom de compte, adresse IP privée, chemin d’installation local ou historique sportif n’est nécessaire dans ce dépôt.

## Installation locale

1. Copier le dossier dans un chemin réservé à l’utilisateur local.
2. Installer Python 3, `rclone` et les outils nécessaires.
3. Créer l’environnement et installer les dépendances :

   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   cp running.env.example running.env
   ```

4. Configurer un remote rclone en lecture seule vers le dossier d’exports Health Sync. Ne jamais committer `running.env` ou `~/.config/rclone/rclone.conf`.
5. Lancer `./running.sh status` ou `./running.sh today`.

Commandes disponibles : `sync`, `parse`, `today`, `week`, `month`, `last`, `status`, `check` et `dashboard`. La synchronisation utilise `rclone copy`, sans suppression des sources locales ou distantes.

## Dashboard

`dashboard.template.html` est un modèle sans données personnelles. `bin/build_dashboard.py` y injecte les activités normalisées locales pour produire `dashboard.html`; ce fichier est exclu du dépôt.

Le serveur HTTP exige un fichier d’identifiants local avec permissions `0600`. Par défaut, la version portable se lie à `127.0.0.1`. Pour un accès LAN, renseigner explicitement l’adresse d’écoute privée et restreindre l’accès au sous-réseau de confiance. Le bouton de mise à jour requiert authentification et requête de même origine; le déclencheur système utilise une socket Unix dédiée. Le HTTP Basic n’est pas chiffré : ne pas exposer le port à Internet.

Les exemples systemd de `deploy/` sont des modèles : remplacer les marqueurs de configuration avant installation et vérifier les chemins/droits localement.

## Données et qualité

Le parseur conserve les champs absents comme indisponibles. Les exports ne sont rapprochés que si le type d’activité correspond; les variantes FIT cohérentes avec `vitesse moyenne × durée` sont préférées en cas de conflit. Les corrections de classification doivent être vérifiées sur les exports sources.

## Dépendances

Versions Python épinglées dans `requirements.txt` : `fitparse` et `gpxpy`. `rclone` est installé séparément par l’administrateur.

Aucune licence n’est déclarée dans cette sauvegarde; tous droits réservés par défaut.
