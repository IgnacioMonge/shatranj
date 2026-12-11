<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>Les échecs en ligne sur la famille ZX Spectrum et les ordinateurs actuels.</strong><br>
  Direct TCP ou MQTT · ZX Spectrum Classic, Next et Spectranext · Windows, macOS et Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.5-blue" alt="Version 1.5">
  <img src="https://img.shields.io/badge/protocoles-Direct%20TCP%20%7C%20MQTT-2ea44f" alt="Protocoles : Direct TCP et MQTT">
  <img src="https://img.shields.io/badge/bureau-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="Ordinateurs : Windows, macOS et Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum : Classic, Next et Spectranext">
  <img src="https://img.shields.io/badge/licence-GPL--2.0-555" alt="Licence : GPL 2.0">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a><br>
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest">Télécharger</a> ·
  <a href="docs/README.md">Documentation pour les développeurs</a> ·
  <a href="client/README.md">Guide du client Qt</a>
</p>

---

Avec Shatranj, jouez aux échecs en réseau sur un Spectrum 48K d’origine, un Spectrum Next, un
Spectrum équipé d’une cartouche Spectranext ou le client Qt pour Windows, macOS et Linux. Tous les
clients utilisent le même protocole et les mêmes règles : deux joueurs peuvent s’affronter quelles
que soient leurs plateformes.

Jouez entre deux Spectrum, entre un Spectrum et un ordinateur ou entre deux ordinateurs. Choisissez
une connexion directe si l’invité peut joindre l’hôte, ou un salon MQTT si la liaison directe est
peu pratique. Vous n’avez besoin ni d’un compte ni d’un serveur central de parties.

## Pourquoi Shatranj ?

|  |  |
| --- | --- |
| **Adversaires** | Spectrum ↔ Spectrum, Spectrum ↔ ordinateur ou ordinateur ↔ ordinateur |
| **Connexion** | Direct TCP, MQTT via un serveur et un salon communs, ou MATCH sur Spectranext |
| **Plateformes** | ZX Spectrum Classic, Spectrum Next, Spectranext, Windows, macOS et Linux |
| **Pendant la partie** | Indication des coups légaux, horloges, historique, discussion, nulle, abandon, reprise d’un coup, sauvegardes et statistiques |
| **Relecture** | Revoyez hors ligne un PGN ou un journal Spectrum complet. Ouvrez une sauvegarde Qt pour retrouver sa position. |
| **Stockfish** | Le client de bureau peut confier votre camp à Stockfish contre n’importe quel adversaire |
| **Reprise après interruption** | Les clients Spectrum reprennent une partie après un plantage, une réinitialisation ou une coupure de courant |
| **Déroulement commun** | Tous les clients partagent les mêmes règles, le même protocole et le même déroulement de session |
| **Versions rétro natives** | TAP + OVL + DAT pour Classic et Spectranext, un seul NEX autonome pour Next |

## Nouveautés de la version 1.5 — Move by Move

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/screenshots/shatranj-1.5-hero.png">
    <img src="docs/screenshots/shatranj-1.5-hero.webp" alt="La partie de l’Opéra de Morphy jouée en direct en 3D sur un ZX Spectrum Classic, un Spectrum Next et le client de bureau" width="880">
  </picture>
</p>

- **La 3D sur tous les écrans.** Classic (avec 128 Kio de RAM divMMC) et Spectranext dessinent les pièces CLASSIC, ISOMET et SCULPT. Sur Next, CALIF, MPCHESS et TOTOY ont leurs propres modèles 3D. Sur ordinateur, faites pivoter la caméra et zoomez. Changez VIEW dans Setup ou en cours de partie.
- **Revoir une partie hors ligne.** Parcourez un PGN ou une partie Spectrum enregistrée, coup par coup, sur Spectrum ou sur ordinateur. Sur Spectrum, **GOTO** saute à un coup, **AUTO** rejoue la partie et **F** marque un favori.
- **Notes privées.** Sur Spectrum, **OFFER → NOTE** attache une note à la position. Elle est enregistrée avec la partie et réapparaît quand vous la revoyez sur Spectrum ou sur ordinateur.
- **Promotion en n’importe quelle pièce sur Spectrum.** Prévisualisez dame, tour, fou ou cavalier sur la case, puis confirmez.
- **Son et statistiques en direct.** Les signaux AY, ou le haut-parleur du 48K, annoncent le coup adverse, l’échec, les propositions et le chat. Sur Classic et Next, **STATS** reste ouvert pendant que vous jouez.
- **Plus facile de se retrouver.** Si un broker MQTT tombe, l’hôte choisit l’un des deux brokers de secours et partage le nouveau code de salon. Les parties MATCH sur Spectranext peuvent être privées grâce à un code de quatre caractères.
- **Six langues.** Le manuel du client de bureau (**F1**) et ce guide existent en anglais, espagnol, français, allemand, chinois et japonais.

<p align="center">
  <a href="docs/releases/1.5.fr.md"><strong>Notes de version 1.5</strong></a> ·
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><strong>Télécharger Shatranj 1.5</strong></a>
</p>

## Sommaire

- [Nouveautés de la version 1.5 — Move by Move](#nouveautés-de-la-version-15--move-by-move)
- [Plateformes et protocoles](#plateformes-et-protocoles)
- [Téléchargement](#téléchargement)
- [Installation](#installation)
- [Démarrage rapide](#démarrage-rapide)
- [Galerie](#galerie)
- [Jeux de pièces et thèmes d’échiquier](#jeux-de-pièces-et-thèmes-déchiquier)
- [Jouer avec Shatranj](#jouer-avec-shatranj)
- [Compiler depuis les sources](#compiler-depuis-les-sources)
- [Développement](#développement)
- [Crédits et licence](#crédits-et-licence)

## Plateformes et protocoles

| Client | Plateformes | Modes réseau | Distribution |
| --- | --- | --- | --- |
| Client de bureau Qt | Windows, macOS, Linux | Direct TCP, MQTT | Paquet ou exécutable pour le système choisi |
| ZX Spectrum Classic | ZX Spectrum 48K ou 128K | Direct TCP, MQTT | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| Spectrum Next | ZX Spectrum Next | Direct TCP, MQTT | `SHATRANJ.nex` |
| Spectranext | ZX Spectrum avec cartouche Spectranext | Direct TCP, MQTT, MATCH (firmware 1.2+) | Lancement direct ou installation guidée depuis le Web |

En Direct TCP, les deux appareils communiquent directement : l’invité doit pouvoir joindre l’adresse
et le port de l’hôte. Avec MQTT, les deux clients rejoignent le même serveur et le même salon sans
avoir à accepter de connexion entrante directe.

### Matériel Spectrum

Sur Classic et Next, le jeu en réseau nécessite une liaison UART-ESP compatible avec le firmware
ESP-AT. Le Classic utilise aussi divMMC/esxDOS pour charger ses fichiers OVL et DAT. Une UART
compatible ZX-Uno nécessite le contrôle de flux CTS en émission côté ESP.
[NetManZX](https://github.com/IgnacioMonge/NetManZX) applique ce réglage. Sur Next, seul le fichier
NEX est à copier. L’édition Spectranext utilise le réseau de la cartouche et demande le firmware 1.0
ou ultérieur (1.2+ pour MATCH). Son adresse Web permet de la lancer directement ou de passer par
l’installateur guidé.

## Téléchargement

Téléchargez la [dernière version prête à jouer](https://github.com/IgnacioMonge/shatranj/releases/latest). Prenez le paquet de votre système sur ordinateur, les trois fichiers sur Classic ou le NEX autonome sur Next. L’édition Spectranext se lance depuis son adresse Web. Voir [Cartouche Spectranext](#cartouche-spectranext).

## Installation

### Ordinateur

Téléchargez le paquet pour Windows, macOS ou Linux, extrayez-le si nécessaire et lancez Shatranj.
Deux ordinateurs peuvent jouer ensemble sans matériel Spectrum.

### ZX Spectrum Classic

Copiez `SHATRANJ.tap`, `SHATRANJ.OVL` et `SHATRANJ.DAT` dans le même répertoire de la carte divMMC,
gardez leurs noms et chargez `SHATRANJ.tap`.

### Spectrum Next

Copiez `SHATRANJ.nex` sur la carte SD du Next et lancez-le depuis le navigateur de NextZXOS.

### Cartouche Spectranext

1. Installez le **firmware Spectranext 1.0 ou ultérieur**. Avec une version plus ancienne, le
   démarrage s’arrête sur `FIRMWARE OUTDATED: SEE README`. Configurez la cartouche et le Wi-Fi en
   suivant les
   [instructions officielles de Spectranext](https://docs.spectranext.net/tutorials/setting-up-mounts).
2. Dans le menu Spectranext, choisissez **Load Resource URL** et saisissez l’une de ces adresses :
   - <code>https://ignaciomonge.github.io/shatranj/</code> pour jouer directement sans installation.
     La cartouche télécharge Shatranj à chaque démarrage et lance ainsi la dernière version.
   - <code>https://ignaciomonge.github.io/shatranj/install/</code> pour lancer l’installateur guidé.
     Il installe Shatranj sur la cartouche puis le démarre. Ensuite, lancez `SHATRANJ.ZX` depuis le
     XFS local. Rechargez l’adresse pour mettre le jeu à jour.
3. Dans les deux cas, réglages et sauvegardes restent sur la cartouche. Ils sont communs aux deux
   modes de lancement et sont conservés lors des mises à jour.
4. Pour **MATCH**, installez le firmware **1.2 ou ultérieur**. Avec un firmware compatible plus
   ancien, LINK propose DIRECT et MQTT et affiche `MATCH NEEDS FIRMWARE 1.2+` lorsque vous
   sélectionnez le champ. Une configuration MATCH sauvegardée s’ouvre en DIRECT.

Une archive ZIP de GitHub Releases ne peut pas être montée sur le Spectranext. Saisissez l’une des
adresses HTTPS ci-dessus.

## Démarrage rapide

1. Lancez Shatranj sur les deux appareils.
2. Choisissez **Host** sur l’un et **Guest** sur l’autre.
3. Sélectionnez **Direct** ou **MQTT** des deux côtés.
4. En Direct, saisissez l’adresse et le port de l’hôte chez l’invité. En MQTT, indiquez le même
   serveur, le même port et le même salon sur les deux appareils.
5. L’hôte choisit sa couleur et lance la partie. L’invité attend la connexion et joue lorsque
   l’indicateur de tour lui donne le trait.
6. Pendant la partie, communiquez via le panneau de discussion ou la ligne de saisie du Spectrum.

### MATCH (Spectranext)

Les deux joueurs doivent avoir une cartouche Spectranext avec le firmware 1.2 ou ultérieur (1.4
recommandé) et des adresses IP publiques différentes. Dans Setup, choisissez **LINK MATCH**. L’hôte
choisit **CREATE**, son nom et sa couleur, puis démarre. Il apparaît dans le salon sous `NAME (W)`
ou `NAME (B)`. L’adversaire choisit **JOIN**, démarre, sélectionne l’hôte avec Haut/Bas puis appuie
sur ENTER ou SPACE. BREAK annule.

Pour une partie privée, l’hôte active **CODE ON** dans Setup et communique le code à quatre
caractères, qui reste visible dans la ligne d’état. L’invité le saisit dans **CODE** avant de
démarrer. Lorsqu’il appuie sur START, l’hôte apparaît dans la liste avec `*`. Si le code est erroné,
la liste reste ouverte et affiche `WRONG CODE`.

MATCH met les cartouches en relation via le service du firmware, puis utilise le protocole de jeu
DIRECT de Shatranj. Contre un Classic, un Next ou le client Qt, choisissez DIRECT ou MQTT des deux
côtés.

### Direct TCP

L’hôte écoute sur le port TCP configuré. Transmettez son adresse et son port à l’invité et vérifiez
que le pare-feu et le routage autorisent la connexion. Direct n’utilise pas de serveur MQTT.

### MQTT

Les deux clients rejoignent le même serveur et le même salon. MQTT convient lorsqu’une liaison
directe est peu pratique et que les deux appareils peuvent joindre le serveur. La deuxième lettre du
code désigne le serveur : `C` pour HiveMQ (par défaut), `D` pour Mosquitto ou `E` pour EMQX. Si l’un
est indisponible, l’hôte en choisit un autre et communique le nouveau code.

## Galerie

### La 3D sur ZX Spectrum

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-classic-3d.png" alt="Pièces CLASSIC, ISOMET et SCULPT en 3D sur ZX Spectrum Classic, chacune sur une palette différente" width="880"><br>
  <sub>Classic et Spectranext : CLASSIC, ISOMET et SCULPT sur trois des cinq palettes d’échiquier.</sub>
</p>

### La 3D sur Spectrum Next

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-next-3d.png" alt="Pièces CALIF, MPCHESS et TOTOY en 3D sur Spectrum Next, avec des losanges rouges sur les coups légaux du fou en c4" width="880"><br>
  <sub>CALIF sur Blue 3, MPCHESS sur Green et TOTOY sur Wood. Les losanges rouges indiquent les coups légaux de la pièce sélectionnée.</sub>
</p>

### La 3D sur ordinateur

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-desktop-3d.png" alt="L’échiquier 3D du client de bureau avec les jeux de pièces Merida, California, Gioco et Kiwen-suwi" width="880"><br>
  <sub>Merida, California, Gioco et Kiwen-suwi. Activez la caméra pour pivoter et zoomer.</sub>
</p>

### Revoir et annoter

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-review.png" alt="Setup du Spectrum avec GAME sur REVIEW, et la partie de l’Opéra revue en 3D avec son commentaire PGN à côté de l’échiquier" width="592"><br>
  <sub>GAME : REVIEW dans Setup, puis la partie de l’Opéra en 3D avec son commentaire PGN sous INFO.</sub>
</p>

## Jeux de pièces et thèmes d’échiquier

Sur Spectrum, choisissez-les dans Setup ou sous **THEME** en cours de partie. Sur ordinateur,
ouvrez **Preferences → Board**.

### ZX Spectrum Classic et Spectranext

Classic et Spectranext proposent trois jeux de pièces de 16×16, **BERRY**, **SPICY** et **PIXEL**,
et cinq palettes : **Classic**, **Blue**, **Green**, **Cyan** et **Magenta**.

Avec **VIEW** sur **3D**, l’option **SET** dans Setup et dans le menu de partie permet de choisir
**CLASSIC** (Shatranj 2), **ISOMET** (base carrée en vue isométrique) ou **SCULPT** (pièces
sculptées).

<table>
  <tr>
    <th>Jeux de pièces</th>
    <th>Thèmes d’échiquier</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="Jeux de pièces BERRY, SPICY et PIXEL" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Thèmes Classic, Blue, Green, Cyan et Magenta" width="620"></td>
  </tr>
</table>

### ZX Spectrum Next

Le client Next utilise des sprites matériels de 16×16 avec trois jeux de pièces dérivés de Lichess,
**California**, **MPChess** et **TotoY**, et cinq thèmes RGB333 : **Black & White**, **Blue 3**,
**Green**, **Brown** et **Wood**. Avec **VIEW** sur **3D**,
chaque jeu a ses propres pièces 3D sur un échiquier de 640×256.

<table>
  <tr>
    <th>Jeux de pièces du Next</th>
    <th>Thèmes d’échiquier du Next</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Jeux de pièces California, MPChess et TotoY sur Spectrum Next" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Thèmes Black & White, Blue 3, Green, Brown et Wood sur Spectrum Next" width="620"></td>
  </tr>
</table>

### Ordinateur

Le client Qt propose six jeux de pièces, **california**, **gioco**, **kiwen-suwi**, **merida**,
**mpchess** et **totoy**, et cinq textures d’échiquier. Chaque jeu a aussi des pièces 3D pour
**View: 3D board**.

## Jouer avec Shatranj

L’hôte lance la partie. Les deux joueurs peuvent proposer la nulle, demander la reprise d’un coup ou
la restauration d’une sauvegarde compatible. Seul le joueur au trait peut jouer.

À la fin d’une partie, la revanche n’est pas automatique. Seul l’hôte peut la proposer. Sur
Spectrum, après le résultat, une touche affiche `S:STATS  RESTART? Y/N` chez l’hôte et
`S:STATS  WAITING OPPONENT` chez l’invité. S ouvre les statistiques et une touche ramène au jeu.
L’hôte appuie sur Y pour demander une nouvelle partie. Un refus ou BREAK clôt la session des deux
joueurs. Qt propose **Game stats** aux deux joueurs et **Restart Game** à l’hôte. Les statistiques
comptent le temps des tours terminés et les prises. Après un chargement, elles ne couvrent que la
suite de la partie.

### Revoir une partie

La relecture fonctionne hors ligne et laisse le fichier intact. Sur Spectrum, choisissez **REVIEW**
dans le champ GAME de Setup, puis **LOAD**. La liste contient vos sauvegardes et les fichiers `.PGN`
copiés dans `/SYS/CONFIG` (`/CFG` sur Spectranext). Sur une carte SD FAT de Classic ou de Next, vous
pouvez garder le nom long du PGN. La liste affiche son alias court, par exemple `TORNEO~2`, et
reconnaît l’extension en majuscules ou minuscules. TYPE indique PGN ou STJ. **F** ajoute ou retire
un favori. Une étoile précède son nom. **SAVE** conserve les réglages de REVIEW pour le prochain
démarrage. O/P ou les flèches parcourent les coups, Q/A vont au début ou à la fin. **PLAY → GOTO**
mène au numéro de coup voulu. **AUTO** lance la lecture dès l’ouverture et **EVERY** en règle
l’intervalle (1 à 99 secondes). **NOTES** affiche les commentaires PGN ou les notes STJ2, **INFO**
les détails de la partie. **THEME** permet de retourner l’échiquier, d’alterner entre 2D et 3D et de
changer la notation.

Sur ordinateur, déconnectez-vous et cliquez sur **Review**. Parcourez les coups d’un PGN contenant
une seule partie depuis la position initiale ou ceux d’un journal Spectrum complet. Une sauvegarde
Qt s’ouvre à la position enregistrée.

### Commandes sur ordinateur

| Action | Commande |
| --- | --- |
| Configurer la session | Sélectionnez Direct ou MQTT, Host ou Guest, puis indiquez l’adresse et le port ou le serveur et le salon |
| Déplacer une pièce | Cliquez sur sa case de départ puis sur sa destination |
| Envoyer du texte ou un coup | Saisissez-le dans le champ de discussion et appuyez sur Entrée |
| Sauvegarder ou restaurer | Utilisez les boutons ou `/save [nom]` et `/load [nom]` |
| Inspecter les échanges | Ouvrez **Log** pour lire les messages reçus et émis (RX/TX) |
| Changer l’apparence ou votre nom | **Preferences** (engrenage, Ctrl+, ou Cmd+,) donne accès à l’échiquier, aux pièces, aux indices, au nom et à Stockfish |
| Confier votre camp à Stockfish | Installez-le dans **Preferences > Engine**, réglez éventuellement une pause avant chaque coup et cliquez sur **♞** à côté de l’engrenage. Le bouton devient violet lorsque Stockfish joue. |
| Voir les statistiques | Cliquez sur **Game stats** (histogramme) pendant ou après la partie |
| Vue 3D et plein écran | Cliquez sur **3D** en haut à droite. Activez l’étoile pour tourner la caméra à la souris et zoomer. **F11** agrandit l’échiquier et **Échap** rétablit la fenêtre. |
| Lire le manuel | Appuyez sur **?** ou **F1** et choisissez la langue. [Lire le manuel de bureau](assets/pc-client/manual/manual.fr.md). |

Le client conserve les réglages ainsi que les adresses Direct valides récemment utilisées. Il
affiche également les horloges de la partie, du tour et du coup.

### Commandes sur Spectrum

| Contexte | Commande |
| --- | --- |
| Setup : se déplacer | Haut/Bas ou `Q`/`A` parcourent les champs. Gauche/Droite ou `O`/`P` passent d’un champ à l’autre sur une ligne (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT) |
| Setup : changer une option | Espace ou Entrée passe à la valeur suivante et la valide sur place. Sur une ligne encore sans réponse, la touche valide la valeur affichée et passe à la suite. |
| Setup : modifier du texte | Espace ou Entrée sur CODE, IP, ROOM, TIME ou NAME. Si NAME est vide (ou ROOM, IP ou CODE en mode JOIN), commencez à taper. Caps Shift + `5` à `8` ou BREAK quitte le champ sans saisir de texte. |
| Échiquier : déplacer le curseur | Touches de direction (`5`/`6`/`7`/`8`) ou `Q`/`A`/`O`/`P` |
| Échiquier : choisir départ ou destination | Espace |
| Ouvrir la saisie ou envoyer la ligne | Entrée |
| Ouvrir le menu de partie | **EDIT** (`Caps Shift` + `1` sur le clavier classique) |
| Menu FILE | Choisissez un emplacement avec `Q`/`A`. Entrée/Espace charge un emplacement occupé ou sauvegarde dans un emplacement libre. `S` sauvegarde dans l’emplacement sélectionné. Pour écraser, appuyez sur `Y` ; `N` ou BREAK annule. `E` efface. |
| Statistiques en cours de partie (Classic/Next) | Choisissez **STATS**. Une touche ramène à l’échiquier. |
| Après la partie | `S` ouvre les statistiques. L’hôte répond à `RESTART? Y/N`. |
| Écran À propos | `C` montre les nouveautés (Classic et Spectranext) |

Le menu de partie comporte les onglets **FILE · NTWRK · OFFER · THEME · STATS · INFO**.
Gauche/Droite choisit l’onglet, Haut/Bas l’action, Entrée/Espace confirme. **OFFER → NOTE** ajoute
une note privée à la position. **THEME** regroupe l’échiquier, les pièces (ASSET), les indices, le
retournement, la vue et le son. **INFO** ouvre l’aide ou l’écran ABOUT. STATS reste ouvert quand
votre adversaire joue et actualise les chiffres à la confirmation du coup. Le cadre et les titres
restent en place, les horloges et la connexion restent actives.

### Commandes texte

| Saisie | Effet | Disponibilité |
| --- | --- | --- |
| `e2e4` | Jouer un coup avec ses coordonnées | Qt et Spectrum |
| `/draw` | Proposer la nulle | Qt et Spectrum |
| `/resign` | Abandonner la partie | Qt et Spectrum |
| `/takeback` | Demander la reprise du dernier coup | Qt et Spectrum |
| `/comment texte` | Garder une note privée sur la position après confirmation par Y | Spectrum |
| `/save [nom]` | Sauvegarder la position localement | Qt ; sur Spectrum, utiliser FILE |
| `/load [nom]` | Proposer de restaurer une position sauvegardée | Qt ; sur Spectrum, utiliser FILE |

Tout autre texte est envoyé dans la discussion. Lorsqu’un pion atteint la dernière rangée, Qt et
tous les clients Spectrum affichent une dame sur la case d’arrivée avec un curseur clignotant. Les
flèches, ou les touches de navigation habituelles du Spectrum, parcourent Q/R/B/N. **ENTER**
confirme, **Esc** (Qt) ou **BREAK** (Spectrum) annule. La ligne de notification rappelle les flèches
et ENTER, tandis que la ligne de saisie reste vide. Un coup saisi peut préciser la pièce, par
exemple `e7e8n`. Le groupe OFFER du Spectrum envoie les mêmes commandes `/takeback`, `/draw` et
`/resign`. Sur Qt, lorsque Stockfish joue votre camp, ces trois commandes sont refusées : ces
décisions reviennent au moteur.

## Compiler depuis les sources

Initialisez la dépendance UartZX épinglée après un clonage, une mise à jour ou
un changement de branche :

```sh
git submodule update --init --recursive
```

Pour un nouveau clone, utilisez `git clone --recurse-submodules`. Les archives
de sources de GitHub n’incluent pas le contenu des sous-modules.
`make uartzx-updates` liste les nouveautés d’UartZX sans changer la révision épinglée.

Le Makefile du dépôt fournit les commandes de compilation prises en charge :

```sh
make tap              # TAP + OVL + DAT pour le Spectrum Classic
make nex              # NEX autonome pour le Spectrum Next
make client-test      # compilation et tests du client Qt
make test             # tests du code partagé et du Spectrum sur la machine hôte
```

`make tap` écrit les fichiers du Classic dans `release/`. Gardez TAP, OVL et DAT ensemble.
`make nex` écrit l’image autonome du Next dans `release/Next/SHATRANJ.nex`.

## Développement

Consultez la [documentation pour les développeurs](docs/README.md) pour les prérequis de
compilation, l’architecture, les spécifications du protocole et la validation. Le
[guide Qt](client/README.md) donne les instructions propres au client de bureau.

## Crédits et licence

- **Pièces BERRY :** d’après
  [Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit) de
  [BerryArray](https://berryarray.itch.io).
- **Pièces SPICY :** d’après [Chess Pieces](https://spicygame.itch.io/chess-pieces) de
  [Spicy Game](https://spicygame.itch.io).
- **Pièces PIXEL :** d’après
  [Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/) de
  [Ben Rosen](https://benrosen.github.io).
- **Police Ikkle :** le texte compact sur Spectrum utilise
  [Ikkle 4](https://www.dafont.com/es/ikkle-4.font) de Brixdee comme base.
- Le code et les éléments graphiques de tiers conservent leurs licences et mentions d’origine.

Shatranj est un logiciel libre distribué sous [GNU General Public License v2.0](LICENSE). Les
conditions applicables aux composants tiers figurent dans le
[fichier des mentions légales](THIRD_PARTY_NOTICES.md).

## Auteur

**M. Ignacio Monge Garcia — 2026**

Les signalements de problèmes et les contributions sont les bienvenus dans le
[dépôt officiel](https://github.com/IgnacioMonge/shatranj).

<p align="center"><sub>Le ZX Spectrum joue aux échecs en ligne depuis 2026 avec Shatranj.</sub></p>
