Hermes Running — résumé déterministe des sorties

Commande : ~/.hermes/running/running.sh

Verbes :
  sync   Copie du dossier Google Drive vers data/raw (rclone copy, sans suppression).
  parse  Parse les FIT, TCX, GPX, KML et CSV présents; index et erreurs dans state/.
  today  Sync, parse, puis JSON des activités de course depuis minuit local.
  dashboard Sync, parse et régénère dashboard.html avec les activités parsées.
  Serveur web : service systemd running-dashboard.service, port LAN 8092.
  URL : https://run.maxencecaboche.fr (authentification gérée par le reverse proxy HTTPS).
  Backend : 192.168.1.22:8092 ; les connexions directes sont refusées, seul le proxy 192.168.1.21 est autorisé.
  Le bouton de mise à jour valide l'origine HTTPS publique et utilise une socket Unix dédiée.
  Attention : ne pas exposer le backend HTTP directement à des réseaux non fiables.
  week   Sync, parse, puis JSON des activités de course depuis lundi local.
  month  Sync, parse, puis JSON des activités de course depuis le 1er du mois.
  last   Affiche la dernière activité classée course.
  status Nombre d'activités normalisées, dernière activité, dernier sync et erreurs.
  check  Watchdog; aucune sortie signifie aucun problème détecté.

Fichiers et dossiers :
  running.env               configuration locale (remote et dossier Drive).
  running-job.json          critères de rédaction de l'agent.
  bin/                     scripts déterministes de synchronisation, parsing et rapport.
  data/raw/                 fichiers bruts copiés depuis Health Sync.
  data/activities/          JSON normalisés par activité.
  state/processed.json      empreintes SHA-256 des fichiers analysés.
  state/errors.json         erreurs de traitement récentes.
  state/sync-state.json     date et résultat de la dernière synchronisation.
  state/sync.log            journal rclone.
  .venv/                    environnement Python dédié.

Toutes les activités sont conservées et normalisées; les verbes de résumé
ne retiennent que les activités de course, trail ou tapis. Les exports ne sont
rapprochés que si le type est identique, avec début à ±10 min et distance
proche (écart max 5% ou 150 m). À début/type exacts, les variantes peuvent
être comparées malgré une distance divergente; pour FIT, la cohérence distance
vs vitesse moyenne × durée départage les exports. Priorité de format : FIT,
TCX, GPX, KML, CSV. Le contenu brut n'est jamais effacé par sync. En cas
d'erreur, l'opération s'arrête et l'anomalie est signalée.

Limites de données : les zones cardiaques ne sont pas calculées faute de
zones personnelles configurées; `temps_zones_fc_secondes` vaut null.
Les splits sont produits uniquement si le format fournit une distance
cumulée exploitable et des timestamps. CSV dépend des noms de colonnes
standards reconnus par le parseur. Les valeurs absentes restent null.

Renouveler le jeton rclone :
1. Sur un PC avec navigateur, exécuter :
   rclone authorize drive --drive-scope drive.readonly
2. Autoriser l'accès au compte Google concerné.
3. Sur le DietPi, lancer :
   rclone config update gdrive token '<JSON retourné par authorize>'
4. Vérifier : rclone lsd gdrive:
Le jeton est stocké dans ~/.config/rclone/rclone.conf, jamais dans Hermes
config.yaml ni dans running.env. Ne pas le publier ni l'inscrire dans un log.

Sécurité : scripts limités au compte dietpi (chmod 700); aucune suppression,
remédiation ou action d'écriture vers Google Drive.
  health Résumé santé des 14 derniers jours (sommeil, FC nocturne, pas, VO2max montre).
  notify Message prêt à envoyer si une nouvelle sortie de course vient d'arriver (sinon rien).
  Synchro automatique : running-dashboard-sync.timer (toutes les 30 min, 6 h - 23 h).
  Réglages saisis dans le dashboard : state/user/profil.json, programme.json, annotations.json.
  Purge Google Drive : suspendue (running.sh cleanup = simulation seulement).
  coach-context / programme-show / programme-template / programme-validate <f> / programme-apply <f>
         Programme d'entraînement écrit par l'agent ; stocké dans state/user/programme.json.
  -p <profil>  Tous les verbes acceptent un profil (ex. running.sh -p anais last). Profils : profiles.json.
  import <fichier>...  Importe des fichiers de sortie (.fit/.tcx/.gpx, .gz, .zip) dans le profil choisi.
