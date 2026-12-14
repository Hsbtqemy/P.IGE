# Déployer la preuve de concept P.IGE sur le VPS

Ce guide installe le serveur P.IGE sur le VPS d'Improliante, sous un utilisateur système
séparé, avec **des données de test uniquement**. Il ne touche ni à Improliante ni à tes
données P.IGE actuelles. Compter environ une heure.

Remplace partout `pige.example.org` par le sous-domaine choisi.

## 1. Sous-domaine

Crée chez ton registrar un enregistrement `A` (et `AAAA` si le VPS a une IPv6) de
`pige.example.org` vers l'adresse du VPS. Vérifie avec `dig +short pige.example.org`.

## 2. Utilisateur et dossiers

```sh
sudo adduser --system --group --home /opt/pige pige
sudo install -d -o pige -g pige -m 0750 /opt/pige/app /var/lib/pige /var/lib/pige/data
sudo install -d -o root -g pige -m 0750 /etc/pige
```

## 3. Code et environnement Python (3.11 ou plus)

Sur Ubuntu, le module venv est un paquet à part : `sudo apt install python3-venv git`.

```sh
sudo -u pige git clone --branch poc https://github.com/Hsbtqemy/P.IGE.git /opt/pige/app
sudo -u pige python3 -m venv /opt/pige/venv
sudo -u pige /opt/pige/venv/bin/pip install "/opt/pige/app[server]"
```

## 4. Interface web

Elle se compile avec Node 22.17 ou plus (exigé par SvelteKit 3). Si le Node du système est
plus ancien, installe un Node 22 réservé à P.IGE, sans toucher à celui du système :

```sh
cd /tmp
ARCH=$(uname -m | sed 's/x86_64/x64/; s/aarch64/arm64/')
TARBALL=$(curl -fsSL https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt | grep -o "node-v22[0-9.]*-linux-$ARCH.tar.xz" | head -1)
curl -fsSLO "https://nodejs.org/dist/latest-v22.x/$TARBALL"
curl -fsSL https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt | grep " $TARBALL\$" | sha256sum -c -
sudo mkdir -p /opt/pige/node && sudo tar -xJf "$TARBALL" -C /opt/pige/node --strip-components=1
sudo chown -R root:root /opt/pige/node
/opt/pige/node/bin/node --version
```

Puis, sur le VPS :

```sh
sudo -u pige sh -c 'export PATH=/opt/pige/node/bin:$PATH; cd /opt/pige/app/web && npm ci && npm run build'
```

(Si le Node du système suffit, la partie `export PATH=…;` est inutile.)

Sans Node sur le VPS : lance les deux dernières commandes sur ton ordinateur, puis copie
le dossier `web/build` vers `/opt/pige/app/web/build`.

## 5. Secrets

```sh
sudo -u pige /opt/pige/venv/bin/python -m pige.server hash-password   # mot de passe d'au moins 12 caractères
sudo -u pige /opt/pige/venv/bin/python -m pige.server new-secret
sudo -u pige /opt/pige/venv/bin/python -m pige.server new-token       # garde le jeton pour Thunderbird
sudo install -m 0640 -o root -g pige /opt/pige/app/deploy/pige.env.example /etc/pige/pige.env
sudo nano /etc/pige/pige.env
```

Colle les trois valeurs dans `/etc/pige/pige.env` (pour le jeton, seulement son
empreinte).

## 6. Service

```sh
sudo cp /opt/pige/app/deploy/pige.service /etc/systemd/system/pige.service
sudo systemctl daemon-reload
sudo systemctl enable --now pige
curl -s http://127.0.0.1:8765/api/health      # doit répondre {"status":"ok"}
```

En cas de souci : `journalctl -u pige -n 50`.

## 7. Nginx et HTTPS

Le fichier `deploy/nginx-pige.conf` contient le site et, en commentaire, deux petits
fichiers annexes (limite de débit et en-têtes du proxy) à créer aux chemins indiqués.
Nginx refuse un bloc HTTPS sans certificat : l'installation se fait donc en deux temps.

a. Certificat d'abord, avec seulement le bloc du port 80 :

```sh
sudo cp /opt/pige/app/deploy/nginx-pige.conf /etc/nginx/sites-available/pige
sudo nano /etc/nginx/sites-available/pige   # remplacer pige.example.org, commenter tout le bloc « listen 443 »
sudo ln -s /etc/nginx/sites-available/pige /etc/nginx/sites-enabled/pige
sudo nginx -t && sudo systemctl reload nginx
sudo mkdir -p /var/www/html
sudo certbot certonly --webroot -w /var/www/html -d pige.example.org
```

b. Puis HTTPS : crée les deux fichiers annexes, décommente le bloc 443 et recharge.

```sh
sudo nginx -t && sudo systemctl reload nginx
```

Avec un nginx antérieur à 1.25.1 (Debian 12, Ubuntu 24.04), remplace `http2 on;` par
`listen 443 ssl http2;`, comme indiqué dans le fichier.

## 8. Téléphone et iPad

Ouvre `https://pige.example.org` et connecte-toi.

- **Android (Chrome)** : menu ⋮, puis « Ajouter à l'écran d'accueil » ou « Installer l'application ».
- **iPad (Safari)** : bouton Partager, puis « Sur l'écran d'accueil ».

## 9. Thunderbird

Fabrique le fichier de l'extension sur ton ordinateur :

```sh
cd thunderbird
zip -r ../pige-thunderbird.xpi . -x '*.DS_Store' -x 'test/*' -x 'scripts/*' -x package.json
```

(Le fichier est aussi joint à chaque version publiée sur GitHub, sous le même nom.)

**Mises à jour.** Depuis la 0.3.1, l'extension se met à jour toute seule : Thunderbird lit
`updates.json` dans la version GitHub « thunderbird-updates » (une fois par jour, ou roue
dentée › « Rechercher des mises à jour »). Pour publier une nouvelle version : augmente
`version` dans `thunderbird/manifest.json` et fusionne sur `main` ; le workflow
« Thunderbird extension » construit le `.xpi` et met à jour `updates.json` (avec
l'empreinte SHA-256 du fichier). Une version déjà publiée n'est pas republiée.

Dans Thunderbird : Outils, Modules complémentaires et thèmes, roue dentée,
« Installer un module depuis un fichier », choisis `pige-thunderbird.xpi`. Dans les options
de l'extension, saisis `https://pige.example.org` et le jeton, puis accepte l'accès au site.
Le bouton P.IGE apparaît dans la barre des espaces, à gauche.

## 9 bis. Journal du code (facultatif)

Un projet peut être relié à un dépôt GitHub (page du projet › « Relier un dépôt de
code ») : chaque jour où du code est poussé, sur n'importe quelle branche, une entrée le
résume dans le journal du projet, par chantier de `pilotage/` (pilote) ; les chantiers
ouverts s'affichent sur la page du projet. Rien n'est écrit dans le dépôt.

Pour un dépôt **privé** (et conseillé pour les publics : GitHub limite à 60 requêtes par
heure sans jeton), crée un jeton en lecture seule : GitHub › Settings › Developer
settings › Personal access tokens › *Fine-grained tokens* › Generate new token ;
« Repository access » : les dépôts voulus ; « Permissions » : *Contents* en lecture seule
(*Metadata* suit). Puis, sur le serveur, sans que le jeton s'affiche ni reste dans
l'historique :

```sh
read -rs -p "Jeton GitHub : " T && echo && echo "PIGE_GITHUB_TOKEN=$T" | sudo tee -a /etc/pige/pige.env >/dev/null; unset T
sudo systemctl restart pige
```

**Le plus simple : le dépôt envoie lui-même son journal (`npm run pige`).** Pour un dépôt
qui utilise pilote, public ou privé, sans réglage GitHub ni jeton GitHub. Une fois par
ordinateur :

```sh
npm install -g github:Hsbtqemy/P.IGE   # installe la seule commande pige-envoyer
pige-envoyer --configurer              # adresse de P.IGE + jeton d'accès (celui de Thunderbird)
```

Puis, dans un dépôt relié à un projet (page du projet › « Relier un dépôt de code ») :
`pige-envoyer`, ou `npm run pige` avec `"scripts": { "pige": "pige-envoyer" }` dans son
`package.json`. pilote exporte le journal, qui part directement au serveur P.IGE ; le
projet passe alors en mode « envoyé depuis le dépôt » et n'est plus lu par l'API.

Sur un réseau qui bloque l'accès direct au serveur (université…) mais que le navigateur
traverse par un proxy : `pige-envoyer --proxy http://adresse:port`, une fois. L'envoi
reste direct quand le serveur répond (chez soi) et ne passe par le proxy qu'autrement
(Node 22.21+ ou 24.5+). `pige-envoyer --proxy aucun` l'enlève.

**Avec l'export pilote (dépôts publics) : ni limite ni jeton.** Si le dépôt publie
l'export de pilote sur GitHub Pages, indique son adresse dans « Export pilote » (ex.
`https://hsbtqemy.github.io/mon-depot/`) : P.IGE lit ce seul `journal.json` au lieu de
l'API. Action à mettre dans le dépôt, `.github/workflows/pilote-pages.yml` (Settings ›
Pages › Source : « GitHub Actions » ; pour publier aussi depuis `dev`, ajoute `dev` dans
Settings › Environments › github-pages › Deployment branches) :

```yaml
name: Journal pilote
on:
  push:
    branches: [main, dev]
permissions:
  contents: read
  pages: write
  id-token: write
concurrency:
  group: pages
  cancel-in-progress: true
jobs:
  export:
    runs-on: ubuntu-latest
    environment:
      name: github-pages
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0 # tout l'historique : pilote date les chantiers par les commits
      - uses: actions/setup-node@v4
        with:
          node-version: 20
      - run: npx --yes github:Hsbtqemy/pilote exporter _site --web "https://github.com/${{ github.repository }}/blob/${{ github.ref_name }}/"
      - uses: actions/upload-pages-artifact@v3
        with:
          path: _site
      - uses: actions/deploy-pages@v4
```

Une page GitHub Pages est publique : ne publie pas l'export d'un dépôt privé.

## 10. Vérifier les critères de réussite

1. Sur le téléphone en mode avion, crée une tâche : elle s'affiche « En attente d'envoi ».
2. Coupe le mode avion : elle part seule, sans doublon.
3. Elle apparaît dans l'onglet P.IGE de Thunderbird.
4. Clic droit sur un mail, « P.IGE › Créer une tâche › DICODIACHRO » : la tâche apparaît
   dans le projet, et « Ouvrir le mail » (journal ou détail de la tâche) ramène au mail.
5. Dans une fenêtre privée, `https://pige.example.org/api/tasks` répond 401.

Note ce qui échoue, en particulier le point 4 : c'est là que se trouvent les inconnues
de la preuve de concept (injection du script dans l'onglet de l'espace).

## Mettre à jour

```sh
sudo -u pige git -C /opt/pige/app pull
sudo -u pige /opt/pige/venv/bin/pip install "/opt/pige/app[server]"
sudo -u pige sh -c 'export PATH=/opt/pige/node/bin:$PATH; cd /opt/pige/app/web && npm ci && npm run build'
sudo systemctl restart pige
```

## Clés d'accès (passkeys)

Elles remplacent le mot de passe sur les appareils qui les gèrent (Touch ID, Face ID,
Windows Hello, téléphone Android). Une clé est liée au nom du site : indiquer son adresse
exacte dans l'environnement, une fois.

```sh
grep -q '^PIGE_PUBLIC_ORIGIN=' /etc/pige/pige.env \
  || echo 'PIGE_PUBLIC_ORIGIN=https://pige.example.org' | sudo tee -a /etc/pige/pige.env
sudo systemctl restart pige
```

Ensuite, dans l'interface : **Réglages › Ajouter une clé d'accès sur cet appareil**, sur
chaque appareil (une clé créée sur l'iPhone sert aussi sur l'iPad et le Mac si le
trousseau iCloud est actif). Le mot de passe reste possible.

## Agenda (calendriers ICS)

Rien à configurer sur le serveur : dans l'interface, **Réglages › Calendriers › Suivre un
calendrier**, avec l'adresse ICS (« iCal », « webcal ») ou CalDAV de l'agenda — celle que
Thunderbird affiche dans les propriétés de l'agenda, par exemple
`https://zimbra…/dav/moi%40univ.fr/Calendar/` — et, s'il en demande, un identifiant et un
mot de passe. Le serveur relit chaque calendrier toutes les quinze minutes.

- L'adresse (qui contient souvent un jeton privé) et le mot de passe sont chiffrés dans
  `pige.sqlite3` avec une clé dérivée de `PIGE_SESSION_SECRET`, jamais renvoyés au
  navigateur ni écrits dans les journaux (seul `https://hôte/…` y apparaît).
- Changer `PIGE_SESSION_SECRET` rend ces adresses illisibles : il faut alors les saisir à
  nouveau (le message s'affiche dans Réglages).
- HTTPS seulement ; un mot de passe n'est jamais envoyé en clair, ni à un autre hôte en cas
  de redirection.

### L'agenda de P.IGE dans Thunderbird (flux ICS)

Dans l'autre sens : **Réglages › L'agenda de P.IGE dans Thunderbird › Créer l'adresse**
donne une adresse `https://…/api/agenda-feed/<secret>/pige.ics`, à ajouter dans
Thunderbird (*Nouvel agenda › Sur le réseau*) ou sur un téléphone. On y trouve les
événements ajoutés dans l'Agenda et ce qui est noté à l'avance pour un jour (titre,
heure, projet, « annulé » ; jamais le texte), en lecture seule.

- L'adresse fait office de mot de passe : « Nouvelle adresse » invalide l'ancienne,
  « Désactiver » coupe le flux. Elle est gardée chiffrée dans `auth.sqlite3` (même clé que
  les calendriers : changer `PIGE_SESSION_SECRET` la désactive, il suffit d'en recréer une).
- Le journal du serveur la masque (`/api/agenda-feed/.../pige.ics`). Pour Nginx, le bloc
  `location /api/agenda-feed/` de `nginx-pige.conf` coupe le journal d'accès : à ajouter
  si la configuration a été installée avant.
- Sans `PIGE_PUBLIC_ORIGIN`, l'adresse affichée reprend celle du navigateur.

## Limites connues de la preuve de concept

- Les sessions sont enregistrées côté serveur (`auth.sqlite3`) : « Se déconnecter » et
  « Réglages › Appareils connectés » les ferment vraiment. En dernier recours : changer
  le mot de passe, ou régler `PIGE_SESSIONS_NOT_BEFORE`, puis redémarrer.
- Le serveur et l'application de bureau Tkinter ne doivent pas écrire dans le même
  dossier de données : ils ne se verrouillent pas encore l'un l'autre (étape 2 du plan).

## Retour arrière

`sudo systemctl disable --now pige`, retirer le site Nginx, supprimer `/opt/pige`,
`/var/lib/pige` et `/etc/pige`. Rien d'autre sur le VPS n'est modifié.


## Nouveau modèle de données (API /api/v2)

Depuis l'étape 3, le serveur ouvre aussi une base SQLite `pige.sqlite3` dans `PIGE_DATA_DIR`
(avec ses fichiers `-wal` et `-shm`). Elle est créée et mise à jour toute seule au démarrage.
Les anciennes routes `/api/tasks` (appli web actuelle, extension Thunderbird) continuent
d'utiliser les fichiers JSON.

### Sauvegarde quotidienne

Une copie simple de `pige.sqlite3` pendant que le service tourne peut être incohérente :
le script `pige-sauvegarde` utilise la sauvegarde intégrée de SQLite, archive aussi les
fichiers JSON, et garde 14 jours dans `/var/lib/pige/sauvegardes`.

```sh
sudo install -m 755 /opt/pige/app/deploy/pige-sauvegarde /usr/local/bin/pige-sauvegarde
sudo cp /opt/pige/app/deploy/pige-sauvegarde.service /opt/pige/app/deploy/pige-sauvegarde.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pige-sauvegarde.timer
sudo systemctl start pige-sauvegarde.service      # une première sauvegarde tout de suite
sudo ls -l /var/lib/pige/sauvegardes
```

Restaurer : arrêter le service, remplacer `pige.sqlite3` par la copie voulue (et supprimer
`pige.sqlite3-wal` et `pige.sqlite3-shm`), redémarrer.

Ces sauvegardes restent sur le VPS : pour se protéger d'une panne du serveur lui-même,
les recopier ailleurs de temps en temps (par exemple `scp` vers un autre ordinateur).

Variable facultative : `PIGE_TIMEZONE` (par défaut `Europe/Paris`), qui découpe les journées
dans les relevés de temps.
