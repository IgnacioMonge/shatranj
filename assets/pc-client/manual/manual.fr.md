# Manuel de Shatranj

Shatranj permet de jouer aux échecs en réseau. Depuis un ordinateur, vous pouvez affronter un autre joueur sur ordinateur, ZX Spectrum, ZX Spectrum Next ou SpectraNext. Utilisez Direct sur votre réseau local ou MQTT sur Internet.

## Premiers pas

1. Convenez du mode de connexion avec votre adversaire : **Direct** sur le même réseau ou **MQTT** par Internet.
2. Choisissez qui héberge (**Host**) et qui rejoint (**Guest**). L’hôte choisit les couleurs et lance chaque partie.
3. Réglez la connexion sur la première ligne, choisissez votre rôle sur la deuxième et cliquez sur **Connect**.
4. Quand les deux joueurs sont connectés, l’hôte clique sur **Start Game**.

Ouvrez **Preferences** (engrenage, Ctrl+, ou Cmd+,) pour régler votre nom, l’échiquier, les pièces et Stockfish. Le bouton **?** ou F1 ouvre ce manuel. Le sélecteur en haut permet de changer de langue.

## Se connecter

### Direct sur le réseau local

- **Host** : choisissez `Direct` et `Host`. Communiquez à votre adversaire l’adresse IP locale affichée et le port (5000 par défaut). Cliquez sur **Connect**. L’indication `LISTENING` signifie que vous attendez l’invité.
- **Guest** : choisissez `Direct` et `Guest`, saisissez l’adresse IP et le port de l’hôte, puis cliquez sur **Connect**. La liste à côté du champ conserve les adresses récentes.

### MQTT sur Internet

- Les deux joueurs choisissent `MQTT` et le même salon. Son code comprend `N`, la lettre du serveur et quatre chiffres hexadécimaux, par exemple `NC1A2B`. Les serveurs utilisent le port 1883 : `C` pour `broker.hivemq.com`, `D` pour `test.mosquitto.org` et `E` pour `broker.emqx.io`.
- Si le serveur est indisponible, l’hôte en choisit un autre dans la liste **HOST** et transmet le nouveau code. Lorsque l’invité le saisit, son client sélectionne le bon serveur.
- L’un des joueurs choisit **Host**, l’autre **Guest**.

Une fois l’adversaire prêt, la barre du bas indique sa machine : `VS ZX`, `VS NXT`, `VS SPCX`, `VS PC`, `VS MAC` ou `VS LNX`. Cliquez sur **Disconnect** pour quitter.

### MATCH sur SpectraNext

Depuis Shatranj 1.4, deux cartouches SpectraNext équipées du firmware 1.2 ou ultérieur peuvent se retrouver par le service MATCH. Pour jouer entre un ordinateur et une cartouche, choisissez Direct ou MQTT des deux côtés.

## Jouer

- À votre tour, cliquez sur la pièce puis sur sa case d’arrivée. Activez les indices pour voir les cases autorisées. Vous pouvez aussi saisir `e2e4` dans le champ de discussion, ou `e7e8q` pour une promotion en dame.
- Quand un pion atteint la dernière rangée à la souris, quatre pièces apparaissent près de la case d’arrivée. Cliquez sur une pièce pour jouer, ou utilisez **Q/R/B/N** ou les flèches pour la prévisualiser et **Entrée** pour confirmer. **Échap** ou le bouton de fermeture annule. Le coup est enregistré lorsque le client adverse en accuse réception.
- Le champ de discussion accepte 42 caractères par message. Appuyez sur Entrée pour envoyer.
- Les commandes suivantes se saisissent dans ce même champ :

  ```text
  /draw         proposer la nulle
  /resign       abandonner
  /takeback     demander la reprise du dernier coup
  /save [nom]   sauvegarder la position sur cet ordinateur
  /load [nom]   proposer de reprendre une position sauvegardée
  ```

- Sous le champ, les boutons permettent de demander une reprise, une réinitialisation ou la nulle.
- Les horloges indiquent le temps de la partie et celui du coup en cours.
- Le bouton en forme d’histogramme superpose les statistiques à l’échiquier. Cliquez de nouveau pour les fermer.
- Après la partie, l’hôte peut choisir **Restart Game**. L’invité doit accepter pour rejouer. Un refus met fin à la session des deux joueurs.

## Sauvegarder et charger

Votre adversaire a **60 secondes** pour répondre par Y ou N à une demande de reprise, de nulle, de réinitialisation ou de chargement. Sans réponse, la demande expire des deux côtés et la partie reste connectée, même si le message de retrait se perd. Une acceptation qui croise le retrait est traitée avant le prochain coup afin de garder les deux positions identiques. Pour un chargement, le délai concerne l’accord avant le transfert. Avec un ancien client, il peut être nécessaire de fermer la demande à la main.

- `/save` ou le bouton de sauvegarde utilise le premier emplacement libre. Avec `/save nom`, le fichier s’appelle `nom.stj` et le logiciel demande confirmation avant de le remplacer. Les fichiers se trouvent dans `Documents/Shatranj/Saves`.
- `/load nom` ou le bouton de chargement propose la position à votre adversaire. Il doit accepter et l’hôte doit jouer la même couleur que dans la partie sauvegardée. Vous pouvez aussi charger un fichier `.stj` copié depuis un Spectrum.
- Les statistiques repartent de la position chargée.

### Importer un PGN et revoir une partie

Déconnectez-vous puis cliquez sur **Review** pour ouvrir un fichier `.pgn` ou `.stj`. **First**, **Previous**, **Next** et **Last** parcourent les positions, tout comme les flèches gauche/droite et les touches Début/Fin. Fermez la fenêtre pour revenir au jeu. Cette lecture conserve le fichier d’origine et aucun coup n’est envoyé à un adversaire.

Un PGN doit contenir une seule partie d’échecs depuis la position initiale. Chaque coup est vérifié. Les commentaires et les variantes sont ignorés. Les départs en FEN et les fichiers à plusieurs parties sont refusés. Limites : 1 Mio et 32 767 demi-coups. Un journal STJ1 ou STJ2 complet du Spectrum permet de rejouer les coups. Un STJ2 peut aussi afficher les joueurs, le résultat, la durée et une note privée pour la position affichée. Qt sauvegarde en STJ2 la position et les données de partie. Ses sauvegardes et les journaux partiels s’ouvrent à la position enregistrée.

## Préférences

**OK** enregistre les réglages. **Cancel** abandonne les modifications. Installer, mettre à jour ou désinstaller Stockfish modifie immédiatement les fichiers sur l’ordinateur.

### Échiquier

Vous pouvez changer la texture, le jeu de pièces et les indices de coups légaux même en cours de partie.

Cochez **3D board** sur la ligne **View** ou cliquez sur **3D** en haut à droite du plateau. Le bouton devient **2D** pour revenir. Comme sur Spectrum, vous voyez le plateau en perspective depuis votre camp, avec la texture et la bordure choisies. Ombres et éclairage donnent du relief aux pièces. Les jeux california, mpchess et totoy reprennent les formes du Next. Merida utilise des pièces Staunton classiques.

Cliquez sur une pièce puis sur la destination. Si une pièce masque une partie de la case derrière elle, cliquer sur sa silhouette sélectionne la pièce. Lorsque l’échiquier a le focus, les flèches déplacent un curseur en pointillés. Entrée ou Espace sélectionne sa case. Vous pouvez retourner le plateau ou saisir un coup comme en 2D.

Les commandes restent dans les mêmes coins dans les deux vues : retournement en bas à gauche, plein écran en bas à droite et boutons de vue en haut à droite. En 3D, l’étoile à quatre branches près de **2D** active la caméra. Faites glisser avec le bouton gauche ou droit pour tourner autour du plateau ou changer la hauteur. La molette rapproche ou éloigne la caméra. Un clic simple permet toujours de jouer. Éteignez l’étoile pour fixer la caméra. La maison, visible après un déplacement, ramène la vue derrière votre camp.

Le bouton plein écran ou F11 agrandit le plateau en 2D comme en 3D. Les coups et la discussion restent à droite. F11 ou Échap rétablit la fenêtre.

### Joueur

Votre nom peut contenir dix caractères parmi `A-Z`, `0-9`, `-` et `_`. Votre adversaire le voit en tête de liste des coups. `STOCKFISH` est réservé au moteur. Cet onglet est verrouillé pendant une connexion.

### Moteur

L’onglet **Engine** permet d’installer, mettre à jour ou supprimer Stockfish, de régler son niveau et sa pause avant chaque coup et d’afficher ou masquer le bouton ♞. Il est verrouillé pendant une connexion.

## Jouer avec Stockfish

Stockfish est un moteur d’échecs libre. Il peut jouer votre camp contre tout adversaire, y compris un joueur sur ZX Spectrum.

### Installer ou désinstaller le moteur

- **Install / Update to latest** télécharge la dernière version officielle pour votre ordinateur depuis GitHub, vérifie son empreinte SHA-256 et l’installe pour votre seul compte.
- **Uninstall** supprime le moteur téléchargé.
- **Locate existing** permet de choisir un moteur déjà installé. Il doit s’identifier comme Stockfish.

### Confier son camp à Stockfish

Appuyez sur **♞** à côté de l’engrenage. Le bouton devient violet et la barre du bas affiche par exemple `STOCKFISH L5`. Cliquez de nouveau pour jouer vous-même. Le bouton apparaît après installation. **Show Stockfish in the main window**, dans **Preferences → Engine**, permet de le masquer. Réglez le niveau entre 0 (le plus faible) et 20 (le plus fort). Quand Stockfish réfléchit, la bordure devient violette et l’indicateur affiche `STOCKFISH THINKING`. **Connect** est disponible lorsque le moteur est prêt.

Stockfish joue vite. Pour laisser le temps à votre adversaire de demander une reprise, réglez **Pause before each move** entre 0 et 30 secondes (0 par défaut). L’indicateur conserve `STOCKFISH THINKING` pendant la pause. Une reprise, un redémarrage de partie, un chargement, une déconnexion ou la fin de la partie annule le coup en attente. Le moteur réévalue toute nouvelle position. Répondre à une demande de nulle ou de reprise pendant la pause fait repartir le délai.

Quand Stockfish joue votre camp, vous pouvez discuter et répondre aux demandes de nulle ou de reprise. Les boutons pour jouer vous-même, demander une reprise, proposer la nulle ou abandonner sont indisponibles, tout comme `/takeback`, `/draw` et `/resign`. Si l’indicateur affiche `STOCKFISH STOPPED`, `/resign` redevient disponible.

### Ce que voit votre adversaire

- `STOCKFISH` remplace votre nom dans la liste des coups de l’adversaire.
- Une fois par session, au début de la première partie ou à la restauration d’une position, la discussion annonce par exemple `STOCKFISH 19 PLAYS WHITE - LEVEL 5`.
- Le choix du moteur et son niveau sont fixés pour toute la session.

### Licence

Stockfish est distribué sous licence GNU GPL version 3 par ses développeurs (stockfishchess.org). Shatranj télécharge la version officielle sans la modifier et l’exécute comme programme séparé. Les deux projets sont indépendants.

## Jouer contre un ZX Spectrum

Un ZX Spectrum, un Spectrum Next ou un SpectraNext sous Shatranj se connecte comme un ordinateur.

- **Direct** : le Spectrum peut héberger ou rejoindre. Utilisez l’adresse IP de son écran de connexion s’il héberge. S’il rejoint, donnez-lui votre adresse locale.
- **MQTT** : les deux joueurs utilisent le même serveur et le même code de salon.

Les choix de promotion sont transmis de la même façon sur ordinateur et Spectrum. Le Spectrum affiche les noms, les messages et les annonces de Stockfish.

## Dépannage

- **Le pare-feu Windows demande une autorisation** : Windows la demande la première fois que le programme écoute une connexion. Choisissez **Autoriser** pour que les joueurs de votre réseau puissent vous rejoindre. Sur le même ordinateur, `127.0.0.1` fonctionne dans les deux cas.
- **CONNECT FAILED** : vérifiez l’IP, le port, que l’hôte est en attente et que vous êtes sur le même réseau.
- **HOST BUSY** : un invité est déjà connecté à l’hôte.
- **MQTT ne se connecte pas** : vérifiez le serveur, le code de salon et les rôles Host et Guest.
- **Le téléchargement de Stockfish échoue** : vérifiez Internet ou utilisez **Locate existing** avec un moteur installé.
- Le bouton **Log** montre les messages bruts échangés. Ils peuvent aider à décrire un problème.
