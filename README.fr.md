<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>Les échecs en ligne et hors ligne sur la famille ZX Spectrum et les ordinateurs actuels.</strong><br>
  Direct TCP, MQTT ou MATCH · Moteur intégré (CX1.0 / CX+1.0) · ZX Spectrum Classic, Next (2 Mo) et Spectranext · Windows, macOS et Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.6-blue" alt="Version 1.6">
  <img src="https://img.shields.io/badge/protocoles-Direct%20TCP%20%7C%20MQTT%20%7C%20MATCH-2ea44f" alt="Protocoles : Direct TCP, MQTT et MATCH">
  <img src="https://img.shields.io/badge/bureau-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="Ordinateurs : Windows, macOS et Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum : Classic, Next et Spectranext">
  <img src="https://img.shields.io/badge/licence-GPL--3.0--or--later-555" alt="Licence : GPL 3.0 ou ultérieure">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><img src="https://img.shields.io/badge/T%C3%A9l%C3%A9charger-Shatranj%201.6-238636?style=for-the-badge" alt="Télécharger Shatranj 1.6"></a>
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><img src="https://img.shields.io/badge/Moteur-Shatranj%20CX1.0-8957e5?style=for-the-badge" alt="Moteur Shatranj CX1.0"></a>
</p>

---

Jouez aux échecs à deux sur un Spectrum 48K d’origine, un Spectrum Next de 2 Mo, un Spectrum équipé d’une cartouche Spectranext ou le client Qt pour Windows, macOS et Linux — via Direct TCP, MQTT ou MATCH sur Spectranext, sans compte ni serveur central. Sans adversaire sous la main, Shatranj joue contre vous hors ligne sur le Spectrum lui-même grâce à son moteur Z80 intégré ([CX1.0 / CX+1.0](https://ignaciomonge.github.io/shatranj/engine/)).

## Nouveautés de la version 1.6

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-hero.png" alt="Setup sur Spectranext avec GAME sur CPU, LEVEL 9 et THINK activé au-dessus d’un échiquier 3D, à côté d’une partie en 3D contre CX1.0 sur ZX Spectrum 128K avec ANALYSIS affichant la variante explorée" width="880">
</p>

<p align="center">
  <img src="docs/assets/cx1-results.svg#gh-light-mode-only" alt="Shatranj (CX1.0 / CX+1.0) sur 300 parties par match Classic (200 sur Next 2 Mo). Classic horloge propre : 91,7 % vs Colossus 4.2, 77,2 % vs Quirkafleeg 2.9, 71,2 % vs Quirkafleeg NNUE 128K et 55,0 % vs Stockfish 19 à 2100. Next 2 Mo 28 MHz 1-wait : 79,3 % vs Quirkafleeg Next Beta 2. Limite 10 s Classic : 96,7 % vs Colossus 4.2 et 77,7 % vs Quirkafleeg 2.9" width="880">
  <img src="docs/assets/cx1-results-dark.svg#gh-dark-mode-only" alt="Shatranj (CX1.0 / CX+1.0) sur 300 parties par match Classic (200 sur Next 2 Mo). Classic horloge propre : 91,7 % vs Colossus 4.2, 77,2 % vs Quirkafleeg 2.9, 71,2 % vs Quirkafleeg NNUE 128K et 55,0 % vs Stockfish 19 à 2100. Next 2 Mo 28 MHz 1-wait : 79,3 % vs Quirkafleeg Next Beta 2. Limite 10 s Classic : 96,7 % vs Colossus 4.2 et 77,7 % vs Quirkafleeg 2.9" width="880">
</p>

<p align="center">
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><strong>Rapport interactif CX1.0</strong></a> ·
  <a href="docs/engine.md"><strong>Guide du moteur</strong></a> ·
  <a href="docs/releases/1.6.fr.md"><strong>Notes de version 1.6</strong></a> ·
  <a href="#galerie-et-jeux-de-pièces"><strong>Galerie</strong></a> ·
  <a href="#démarrage-rapide"><strong>Démarrage rapide</strong></a>
</p>

<table>
  <tbody>
    <tr>
      <td><strong>Jouer hors ligne contre Shatranj</strong><br><code>GAME → CPU</code> exécute CX1.0 sur Classic avec divMMC et Spectranext, et CX+1.0 sur Next 2 Mo (table 512 KiB, bitbase KPK 3 pièces, NNUE <code>H=32</code> 8 bits). Sans réseau, sans PC.</td>
      <td><strong>Dix niveaux et THINK</strong><br>Des erreurs de débutant au LEVEL 0 à ~10 s/coup au LEVEL 9 (le Next cherche jusqu’à 13 demi-coups à 28 MHz). <strong>THINK</strong> est activé par défaut tandis qu’<strong>ANALYSIS</strong> affiche la variante.</td>
    </tr>
    <tr>
      <td><strong>Livre d’ouvertures et finales</strong><br>294 positions dans le livre, plus les connaissances pour mater avec fou et cavalier et tenir les nulles classiques de finale.</td>
      <td><strong>Sauvegarder, reprendre et revoir les parties CPU</strong><br>Dix emplacements dédiés avec notes privées (<code>OFFER → NOTE</code>). Sauvegardez ou reprenez à tout moment via <code>FILE → SAVE</code> / <code>FILE → LOAD</code>, ou relisez dans <strong>REVIEW</strong>.</td>
    </tr>
    <tr>
      <td><strong>Démarrer sans réseau</strong><br>Un Spectrum qui ne trouve pas de réseau au démarrage ouvre Setup de lui-même, prêt pour <strong>CPU</strong> ou <strong>REVIEW</strong>.</td>
      <td><strong>3D redessinée et davantage de Z80</strong><br>Pièces 3D CLASSIC et SCULPT plus nettes sur Classic et Spectranext, aides de coup plus rapides et plus de mémoire libre sur chaque Spectrum.</td>
    </tr>
  </tbody>
</table>

## Plateformes et capacités

| Client | Plateformes | Modes réseau et hors ligne | Distribution |
| --- | --- | --- | --- |
| **Client de bureau Qt** | Windows, macOS, Linux | Direct TCP, MQTT, assistant Stockfish, Relecture | Paquet ou exécutable pour le système |
| **ZX Spectrum Classic** | ZX Spectrum 48K ou 128K | Direct TCP, MQTT, CPU hors ligne (9 demi-coups) | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| **Spectrum Next** | ZX Spectrum Next (2 Mo, 28 MHz) | Direct TCP, MQTT, CPU hors ligne (13 demi-coups) | `SHATRANJ.nex` (autonome) |
| **Spectranext** | ZX Spectrum avec cartouche Spectranext | Direct TCP, MQTT, MATCH (fw 1.2+), CPU hors ligne | Lancement direct ou installateur guidé depuis le Web |

- **Tous les clients jouent entre eux :** mêmes règles, même protocole réseau, indication des coups légaux, horloges, historique, discussion, nulle/abandon/reprise, sauvegarde/restauration et statistiques en direct.
- **Résistant et utilisable hors ligne :** les Spectrum reprennent une partie interrompue après plantage, reset ou coupure ; **REVIEW** relit hors ligne PGN, journaux Spectrum et parties CPU, tandis que Qt peut confier votre camp à Stockfish ou ouvrir vos sauvegardes.

> [!NOTE]
> **Matériel Spectrum :** sur Classic et Next, le jeu en réseau nécessite une liaison UART-ESP avec firmware ESP-AT (une UART compatible ZX-Uno exige le contrôle de flux CTS côté ESP, réglé par [NetManZX](https://github.com/IgnacioMonge/NetManZX)) ; MQTT/ROOM exige un firmware ESP-AT compatible `AT+CIPRECVMODE` (testé avec AT 1.7 et 2.x). Next utilise un seul fichier NEX et **exige 2 Mo de RAM** dès la 1.6 ; Spectranext utilise le réseau de la cartouche (firmware 1.0+, 1.2+ pour MATCH). `GAME → CPU` n’a pas besoin de réseau, mais Classic nécessite toujours divMMC/esxDOS pour son OVL et son DAT.

## Téléchargement et installation

Téléchargez la [dernière version prête à jouer](https://github.com/IgnacioMonge/shatranj/releases/latest). Choisissez le paquet de votre système sur ordinateur, les trois fichiers sur Classic ou le NEX autonome sur Next ; l’édition Spectranext démarre directement depuis son adresse Web.

### Ordinateur

Téléchargez le paquet pour Windows, macOS ou Linux, extrayez-le si nécessaire et lancez Shatranj. Deux ordinateurs peuvent jouer ensemble sans matériel Spectrum.

### ZX Spectrum Classic

Copiez `SHATRANJ.tap`, `SHATRANJ.OVL` et `SHATRANJ.DAT` dans le même répertoire de la carte divMMC et chargez `SHATRANJ.tap`. Deux pions tournent au-dessus de `loading` pendant la décompression du jeu et restent à l’écran jusqu’à l’apparition de la bannière.

> [!IMPORTANT]
> Gardez ensemble `SHATRANJ.tap`, `SHATRANJ.OVL` et `SHATRANJ.DAT` issus de la **même compilation**, sans modifier leurs noms.

### Spectrum Next

Copiez `SHATRANJ.nex` sur la carte SD du Next et lancez-le depuis le navigateur de NextZXOS.

> [!IMPORTANT]
> **Spectrum Next 2 Mo obligatoire.** Dès Shatranj 1.6, `SHATRANJ.nex` embarque le réseau neuronal de CX+1.0 dans les banques 48–55 et exige 2 Mo. Un Next 1 Mo ne peut pas lancer la 1.6 (même en réseau) et doit rester sur **Shatranj 1.5**.

### Cartouche Spectranext

1. Installez le **firmware Spectranext 1.0 ou ultérieur** (une version plus ancienne s’arrête sur `FIRMWARE OUTDATED: SEE README`), puis configurez la cartouche et le Wi-Fi selon les [instructions officielles de Spectranext](https://docs.spectranext.net/tutorials/setting-up-mounts).
2. Dans le menu Spectranext, choisissez **Load Resource URL** et saisissez l’une de ces adresses :
   - `https://ignaciomonge.github.io/shatranj/` pour jouer directement sans installation. Shatranj est téléchargé à chaque démarrage : vous lancez toujours la dernière version.
   - `https://ignaciomonge.github.io/shatranj/install/` pour lancer l’installateur guidé sur la cartouche. Lancez ensuite `SHATRANJ.ZX` depuis le XFS local ; rechargez l’adresse pour mettre à jour.
3. Dans les deux cas, réglages et sauvegardes restent sur la cartouche, sont communs aux deux modes de lancement et sont conservés lors des mises à jour.
4. Pour **MATCH**, installez le firmware **1.2 ou ultérieur**. Avec un firmware compatible plus ancien, LINK propose DIRECT et MQTT et affiche `MATCH NEEDS FIRMWARE 1.2+` ; une configuration MATCH enregistrée s’ouvre en DIRECT.

> [!NOTE]
> Une archive ZIP de GitHub Releases **ne peut pas** être montée sur le Spectranext ; saisissez l’une des adresses HTTPS ci-dessus.

## Démarrage rapide

### Jouer contre l’ordinateur

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-cpu-setup.png" alt="Setup Spectrum avec GAME sur CPU, CORE CX1.0, THINK activé et LEVEL 9" width="480">
</p>

1. Dans Setup, réglez **GAME** sur **CPU**.
2. Choisissez votre **COLOR** et un **LEVEL** de 0 à 9. **THINK** est activé par défaut ; désactivez-le si vous préférez.
3. Appuyez sur **START**.

**BREAK** demande à l’ordinateur de jouer son meilleur coup jusque-là. **EDIT** ouvre le menu de partie : **FILE** sauvegarde ou reprend une partie CPU et **GAME** réinitialise ou quitte. La [page CX1.0](docs/engine.md) détaille les commandes, les niveaux et tous les résultats.

### Jeu en réseau (Direct TCP, MQTT et MATCH)

1. Lancez Shatranj sur les deux appareils.
2. Choisissez **Host** sur l’un et **Guest** sur l’autre, puis sélectionnez **Direct** ou **MQTT** des deux côtés (ou **LINK MATCH** sur Spectranext).
3. En **Direct TCP**, saisissez l’adresse et le port de l’hôte chez l’invité et vérifiez pare-feu et routage (Direct n’utilise pas de serveur MQTT). Sur macOS 12+, le récepteur AirPlay occupe le port TCP 5000 par défaut : choisissez un autre port des deux côtés (ou désactivez le récepteur AirPlay) pour héberger en Direct sur un Mac.
4. En **MQTT**, indiquez le même serveur, le même port et le même salon sur les deux appareils ; la deuxième lettre du code désigne le serveur (`C` HiveMQ par défaut, `D` Mosquitto, `E` EMQX — en cas de panne, l’hôte en choisit un autre et communique le nouveau code).
5. En **MATCH (Spectranext)**, les deux joueurs doivent avoir le firmware 1.2+ (1.4 recommandé) sur des IP publiques différentes : l’hôte choisit **CREATE**, nom et couleur, puis démarre (`NAME (W)` ou `NAME (B)`) ; l’adversaire choisit **JOIN**, démarre, le sélectionne avec Haut/Bas et appuie sur ENTER ou SPACE (BREAK annule). Pour une partie privée, l’hôte active **CODE ON** et communique le code à quatre caractères (visible dans la ligne d’état) ; l’invité le saisit dans **CODE** avant de démarrer (`WRONG CODE` garde la liste ouverte, et l’hôte apparaît avec `*` après START). MATCH utilise ensuite le protocole DIRECT ; contre Classic, Next ou Qt, choisissez DIRECT ou MQTT.
6. L’hôte choisit sa couleur et lance la partie ; discutez ou jouez dès que l’indicateur vous donne le trait.

## Galerie et jeux de pièces

### La 3D sur ZX Spectrum

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-classic-3d.png" alt="Pièces CLASSIC, ISOMET et SCULPT en 3D sur Spectranext, chacune sur une palette différente" width="880"><br>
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

### Jeux de pièces et thèmes d’échiquier

Sur Spectrum, choisissez-les dans Setup ou sous **THEME** en cours de partie. Sur ordinateur, ouvrez **Preferences → Board**.

#### ZX Spectrum Classic et Spectranext

Classic et Spectranext proposent trois jeux de pièces de 16×16, **BERRY**, **SPICY** et **PIXEL**, et cinq palettes : **Classic**, **Blue**, **Green**, **Cyan** et **Magenta**.

Avec **VIEW** sur **3D**, l’option **SET** dans Setup et **THEME → ASSET** en cours de partie offrent trois jeux 3D : **CLASSIC** (Shatranj 2), **ISOMET** (pièces isométriques à base carrée) et **SCULPT** (pièces sculptées).

<p align="center">
  <img src="docs/assets/piece-sets-3d.png#gh-light-mode-only" alt="Jeux de pièces 3D CLASSIC, ISOMET et SCULPT sur l’échiquier ZX Spectrum" width="760">
  <img src="docs/assets/piece-sets-3d-dark.png#gh-dark-mode-only" alt="Jeux de pièces 3D CLASSIC, ISOMET et SCULPT sur l’échiquier ZX Spectrum" width="760">
</p>

<table>
  <tr>
    <th>Jeux de pièces 2D</th>
    <th>Thèmes d’échiquier</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="Jeux de pièces BERRY, SPICY et PIXEL" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Thèmes Classic, Blue, Green, Cyan et Magenta" width="620"></td>
  </tr>
</table>

#### ZX Spectrum Next

Le client Next utilise des sprites matériels de 16×16 avec trois jeux de pièces dérivés de Lichess, **California**, **MPChess** et **TotoY**, et cinq thèmes RGB333 : **Black & White**, **Blue 3**, **Green**, **Brown** et **Wood**. Avec **VIEW** sur **3D**, chaque jeu a ses propres pièces 3D sur un échiquier de 640×256.

<table>
  <tr>
    <th>Jeux de pièces du Next</th>
    <th>Thèmes d’échiquier du Next</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Jeux de pièces California, MPChess et TotoY sur Spectrum Next" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Thèmes Black &amp; White, Blue 3, Green, Brown et Wood sur Spectrum Next" width="620"></td>
  </tr>
</table>

#### Ordinateur

Le client Qt propose six jeux de pièces, **california**, **gioco**, **kiwen-suwi**, **merida**, **mpchess** et **totoy**, et cinq textures d’échiquier. Chaque jeu a aussi des pièces 3D pour **View: 3D board**.

## Jouer avec Shatranj et référence

L’hôte lance la partie ; les deux joueurs peuvent proposer la nulle, demander la reprise d’un coup ou la restauration d’une sauvegarde compatible. Seul le joueur au trait peut jouer.

À la fin d’une partie, la revanche n’est pas automatique : seul l’hôte peut la proposer. Sur Spectrum, après le résultat, une touche affiche `S:STATS  RESTART? Y/N` chez l’hôte et `S:STATS  WAITING OPPONENT` chez l’invité. S ouvre les statistiques, Y demande une nouvelle partie, un refus ou BREAK clôt la session. Qt propose **Game stats** aux deux joueurs et **Restart Game** à l’hôte. Les statistiques comptent le temps des tours terminés et les prises ; après un chargement, elles ne couvrent que la suite.

La relecture fonctionne hors ligne et laisse le fichier intact. Sur Spectrum, choisissez **REVIEW** dans Setup puis **LOAD** pour parcourir vos sauvegardes et chaque `.PGN` copié dans `/SYS/CONFIG` (`/CFG` sur Spectranext). Sur carte SD FAT de Classic ou Next, les noms longs de PGN sont conservés (alias court affiché, comme `TORNEO~2`, extension insensible à la casse). TYPE indique PGN ou STJ ; **F** marque un favori (`*`) ; **O/P** ou flèches parcourent les coups ; **Q/A** vont au début/fin ; **PLAY → GOTO** saute à un coup ; **AUTO** lance la lecture dès l’ouverture à l’intervalle **EVERY** (1–99 s) ; **NOTES** affiche commentaires PGN ou notes STJ2 ; **INFO** les détails ; **THEME** retourne l’échiquier, alterne 2D/3D et change la notation ; **SAVE** conserve les réglages de REVIEW. Sur ordinateur, déconnectez-vous et cliquez sur **Review** pour ouvrir un PGN à une partie, un journal Spectrum complet ou une sauvegarde Qt.

<details>
<summary><strong>Commandes sur ordinateur</strong> (client Qt, Stockfish, caméra 3D, manuel)</summary>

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

Le client conserve les réglages ainsi que les adresses Direct valides récemment utilisées. Il affiche également les horloges de la partie, du tour et du coup.

</details>

<details>
<summary><strong>Commandes sur Spectrum</strong> (Setup, curseur, menu FILE, onglets en jeu)</summary>

| Contexte | Commande |
| --- | --- |
| Setup : se déplacer | Haut/Bas ou `Q`/`A` parcourent les champs. Gauche/Droite ou `O`/`P` passent d’un champ à l’autre sur une ligne (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT) |
| Setup : changer une option | Espace ou Entrée passe à la valeur suivante sur place (ou déclenche une ligne d’action) |
| Setup : modifier du texte | Espace ou Entrée sur CODE, IP, ROOM, TIME ou NAME. Si NAME est vide (ou ROOM, IP ou CODE en mode JOIN), commencez à taper. Caps Shift + `5` à `8` ou BREAK quitte le champ sans saisir de texte. |
| Échiquier : déplacer le curseur | Touches de direction (`5`/`6`/`7`/`8`) ou `Q`/`A`/`O`/`P` |
| Échiquier : choisir départ ou destination | Espace |
| Ouvrir la saisie ou envoyer la ligne | Entrée |
| Ouvrir le menu de partie | **EDIT** (`Caps Shift` + `1` sur le clavier classique) |
| Menu FILE | Choisissez un emplacement avec `Q`/`A`. Entrée/Espace charge un emplacement occupé ou sauvegarde dans un emplacement libre. `S` sauvegarde dans l’emplacement sélectionné. Pour écraser, appuyez sur `Y` ; `N` ou BREAK annule. `E` efface. |
| Statistiques en cours de partie | Choisissez **STATS**. Une touche ramène à l’échiquier. |
| Après la partie | `S` ouvre les statistiques. L’hôte répond à `RESTART? Y/N`. |
| Écran À propos | `C` montre les nouveautés (Classic et Spectranext) |

Le menu de partie comporte les onglets **FILE · NTWRK · OFFER · THEME · STATS · INFO**. Gauche/Droite choisit l’onglet, Haut/Bas l’action, Entrée/Espace confirme. Dans une partie contre le CPU, les onglets sont **FILE** (SAVE, LOAD), **GAME** (RESET, LEAVE), **OFFER**, **THEME**, **STATS** et **INFO** (THINK se règle dans Setup). **OFFER → NOTE** ajoute une note privée à la position. **THEME** regroupe l’échiquier, les pièces (ASSET), les indices, le retournement, la vue et le son. **INFO** ouvre l’aide ou l’écran ABOUT. STATS reste ouvert quand votre adversaire joue et actualise les chiffres à la confirmation du coup, sans redessiner le cadre ni les titres ; horloges et connexion restent actives.

</details>

<details>
<summary><strong>Commandes texte et promotion</strong> (<code>/draw</code>, <code>/resign</code>, <code>/takeback</code>, <code>/comment</code>)</summary>

| Saisie | Effet | Disponibilité |
| --- | --- | --- |
| `e2e4` | Jouer un coup avec ses coordonnées | Qt et Spectrum |
| `/draw` | Proposer la nulle | Qt et Spectrum |
| `/resign` | Abandonner la partie | Qt et Spectrum |
| `/takeback` | Demander la reprise du dernier coup | Qt et Spectrum |
| `/comment texte` | Garder une note privée sur la position après confirmation par Y | Spectrum |
| `/save [nom]` | Sauvegarder la position localement | Qt ; sur Spectrum, utiliser FILE |
| `/load [nom]` | Proposer de restaurer une position sauvegardée | Qt ; sur Spectrum, utiliser FILE |

Tout autre texte est envoyé dans la discussion. Lorsqu’un pion atteint la dernière rangée, Qt affiche les quatre pièces près de la case d’arrivée : cliquez sur l’une d’elles, ou choisissez avec Q/R/B/N ou les flèches puis confirmez avec **Entrée** ; **Échap** annule. Tous les clients Spectrum affichent une dame sur la case d’arrivée avec un curseur clignotant : les flèches ou les touches de navigation habituelles parcourent Q/R/B/N, **ENTER** confirme et **BREAK** annule. Sur Spectrum, la ligne de notification rappelle les flèches et ENTER, tandis que la ligne de saisie reste vide. Un coup saisi peut préciser la pièce, par exemple `e7e8n`. Le groupe OFFER du Spectrum envoie les mêmes commandes `/takeback`, `/draw` et `/resign`. Sur Qt, lorsque Stockfish joue votre camp, ces trois commandes sont refusées : ces décisions reviennent au moteur.

</details>

<details>
<summary><strong>Compiler depuis les sources et guides techniques</strong> (<code>make tap</code>, <code>make nex</code>, <code>make test</code>, <code>make client-test</code>)</summary>

Initialisez la dépendance UartZX épinglée après un clonage, une mise à jour ou un changement de branche :

```sh
git submodule update --init --recursive
```

Pour un nouveau clone, utilisez `git clone --recurse-submodules`. Les archives de sources de GitHub n’incluent pas le contenu des sous-modules. `make uartzx-updates` liste les nouveautés d’UartZX sans changer la révision épinglée.

`make nex` utilise un compilateur C++17 sur la machine hôte (`CXX`) pour compiler le compresseur TramaZX fourni. Le client Qt nécessite Qt 6.10 ou ultérieur.

Le Makefile du dépôt fournit les commandes de compilation prises en charge :

```sh
make tap              # TAP + OVL + DAT pour le Spectrum Classic
make nex              # NEX autonome pour le Spectrum Next
make client-test      # compilation et tests du client Qt
make test             # tests du code partagé et du Spectrum sur la machine hôte
```

`make tap` écrit les fichiers du Classic dans `release/`. Gardez TAP, OVL et DAT ensemble. `make nex` écrit l’image autonome du Next dans `release/Next/SHATRANJ.nex`.

Consultez la [documentation pour les développeurs](docs/README.md) pour les prérequis de compilation, l’architecture, les spécifications du protocole et la validation. Le [guide Qt](client/README.md) donne les instructions propres au client de bureau.

</details>

## Crédits et licence

- **Pièces BERRY :** d’après [Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit) de [BerryArray](https://berryarray.itch.io).
- **Pièces SPICY :** d’après [Chess Pieces](https://spicygame.itch.io/chess-pieces) de [Spicy Game](https://spicygame.itch.io).
- **Pièces PIXEL :** d’après [Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/) de [Ben Rosen](https://benrosen.github.io).
- **Police Ikkle :** le texte compact sur Spectrum utilise [Ikkle 4](https://www.dafont.com/es/ikkle-4.font) de Brixdee comme base.
- Le code et les éléments graphiques de tiers conservent leurs licences et mentions d’origine.

Shatranj est un logiciel libre distribué sous [GNU General Public License v3.0](LICENSE) ou ultérieure. Les conditions applicables aux composants tiers figurent dans le [fichier des mentions légales](THIRD_PARTY_NOTICES.md).

## Auteur

**M. Ignacio Monge Garcia — 2026**

Les signalements de problèmes et les contributions sont les bienvenus dans le [dépôt officiel](https://github.com/IgnacioMonge/shatranj).

<p align="center"><sub>Le ZX Spectrum joue aux échecs en ligne depuis 2026 avec Shatranj.</sub></p>
