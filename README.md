# Utilitaires CS2

Utilitaires CS2 transforme des démos GOTV `.dem` et des archives HLTV `.rar` en clips MP4 de lancers de grenades. L’interface s’ouvre dans le navigateur. Le serveur, les démos et les exports restent sur ton PC Windows.

## Setup

1. Récupère le dossier avec **Code → Download ZIP** sur GitHub et extrais-le, ou clone le dépôt avec Git.

   ```powershell
   git clone https://github.com/KozlovAntoine/cs2_demo.git
   cd cs2_demo
   ```

2. Installe Python 3.10 ou plus récent en 64 bits pour Windows, avec Tcl/Tk pour le sélecteur de fichiers. Rends la commande `python` disponible dans le `PATH`, puis vérifie-la avec `python --version` dans PowerShell. Avec l’installeur classique, l’option à cocher est **Add python.exe to PATH**. Les étapes 1 et 2 suffisent pour ouvrir le site et consulter une galerie existante. [Python pour Windows](https://www.python.org/downloads/windows/)
3. Pour générer des clips et afficher les cartes dans l’éditeur de zones, installe l’édition officielle de **CS Demo Manager 3.21.0** pour Windows. Ouvre-la une première fois, sélectionne **Embedded (recommended)** et clique sur **Connect** pour initialiser la base. [Version 3.21.0](https://github.com/akiver/cs-demo-manager/releases/tag/v3.21.0) · [Guide d’installation](https://cs-demo-manager.com/docs/installation)
4. Pour le rendu, installe **CS2** et laisse **Steam** ouvert et connecté au compte **hyperloop2018** : les captures n’utilisent que ce compte, avec ses réglages vidéo et son viseur. Dans les options de l’onglet **Video** d’un match dans CS Demo Manager, installe ou mets à jour **HLAE** et **FFmpeg**. Le bouton **Générer vidéo 9:16** utilise aussi FFmpeg. [Guide vidéo de CS Demo Manager](https://cs-demo-manager.com/docs/guides/video#installingupdating-required-software)
5. Pour ouvrir des archives `.rar`, installe **7-Zip** dans le dossier proposé par l’installeur, ou ajoute son dossier au `PATH`. [7-Zip](https://www.7-zip.org/)
6. Pour enregistrer les positions des joueurs et afficher les commandes de lancer, exécute cette commande depuis le dossier du projet. Le lecteur est facultatif pour générer les clips. [Demoparser](https://github.com/LaihoE/demoparser)

   ```powershell
   python -m pip install --target .local/throw-parser demoparser2==0.42.2 pandas
   ```
7. Pour la page **Montages**, installe [Node.js 22 ou plus récent](https://nodejs.org/), puis lance ces deux commandes depuis le dossier du projet. La première installe le rendu des textes et des effets, la seconde la synchro de la voix. Son modèle (environ 140 Mo) se télécharge à la première utilisation.

   ```powershell
   npm install --prefix .local/hyperframes hyperframes gsap
   ```

   ```powershell
   python -m pip install --target .local/speech faster-whisper
   ```

## Lancer le site

Double-clique sur `Lancer.cmd` dans l’Explorateur, ou lance cette commande dans PowerShell depuis le dossier du projet.

```powershell
python utility_app.py
```

La **Vidéothèque** s’ouvre dans ton navigateur à l’adresse [http://127.0.0.1:38473](http://127.0.0.1:38473). Si le navigateur ne s’ouvre pas, saisis cette adresse manuellement. Utilise **Quitter** dans le site ou **Ctrl+C** dans le terminal pour arrêter le serveur.

Un écran de chargement s’affiche jusqu’à ce que la première page soit prête. Le serveur prépare la vidéothèque dès son démarrage et garde un index des clips dans `exports/.library-cache/library.sqlite3` (`library_index.py`). À chaque ouverture, il ne relit que les exports qui ont changé. La vidéothèque charge ensuite les clips d’une carte quand elle l’affiche, et les commandes d’un lancer quand tu l’ouvres. Ce cache se reconstruit tout seul : tu peux le supprimer sans perdre de données.

Si CS Demo Manager est installé dans un dossier personnalisé, indique le dossier contenant `cs-demo-manager.exe` avec `--csdm`. L’exemple ci-dessous suppose que ce logiciel est dans un dossier voisin. Si le port par défaut est occupé, ajoute `--port 38474` et ouvre l’adresse affichée par la commande.

```powershell
python utility_app.py --csdm "../CS Demo Manager"
```

## Utiliser le site

Dans **Nouvel export**, clique sur **Parcourir…** et sélectionne les `.dem` ou `.rar` à traiter. Maintiens **Ctrl** pour choisir plusieurs fichiers. Choisis le type d’utilitaire, puis clique sur **Générer les clips**. Avec une seule archive sélectionnée, tu peux choisir une démo de l’archive. Avec plusieurs fichiers, toutes les démos de chaque archive sont traitées. **Galeries** donne accès aux exports individuels terminés.

Par défaut, **Potentiels favoris** capture uniquement les lancers distincts dont le score dépasse le seuil. L’application ajuste automatiquement ce seuil pour retrouver au moins **90 % des favoris** sur les démos réservées à la validation. Tu peux renseigner un seuil dans **Options de rendu**. **Tous les lancers distincts** permet de créer des clips pour démarrer le tri. La commande accepte aussi `--score-threshold` et `--all-clips`.

L’analyse enregistre les lancers de tous les utilitaires, y compris ceux qui restent sous le seuil. La heatmap continue de compter ces occurrences et de les filtrer par équipe, joueur, côté ou round. La liste des clips présente les vidéos disponibles. Les lancers et relevés de joueurs sont conservés dans `exports/`.

Pendant un export, **Pause** demande un arrêt entre deux démos. La démo en capture termine ses clips, puis le traitement attend **Reprendre**. **Annuler le traitement** arrête le travail actif, récupère les MP4 finalisés et nettoie les fichiers de travail. Les clips récupérés restent accessibles dans **Galeries**. Une démo interrompue peut être réimportée pour générer les clips manquants. Actualiser le navigateur permet de retrouver les commandes et l’état du traitement.

Chaque export lancé dans le navigateur écrit un fichier `.log` horodaté dans `exports/logs/`. Un lot de plusieurs démos produit un seul journal. Les rendus 9:16 ont leur propre journal dans le même dossier. Les messages d’avancement, les sorties des outils et le détail des erreurs restent disponibles après la fermeture de l’application et le nettoyage des fichiers de travail.

La capture utilise `libx264`. Avec la copie de travail `.local/csdm` et le plugin Windows de CS Demo Manager 3.21.0 testé, l’export règle la pause de stabilisation avant chaque séquence à 0,5 seconde. Les autres versions utilisent la pause de leur plugin.

Si CS Demo Manager livre un rendu incomplet, l’export conserve les MP4 valides et passe à la démo suivante. Le journal indique le nombre de clips conservés et les séquences manquantes. Réimporte la démo pour générer les lancers restants. Le filtre de doublons tient compte des clips déjà conservés.

La **Vidéothèque** regroupe les exports par carte. Le radar affiche les points d’activation par défaut. Le menu **Points** permet d’afficher les positions de départ. Un point numéroté regroupe des lancers proches. Clique sur un repère pour isoler ses clips et afficher leurs départs ou activations reliés par des pointillés. Clique sur le fond du radar pour retrouver tous les repères et la liste filtrée complète. Le bouton **Supprimer** efface le MP4 sélectionné après confirmation et met à jour le catalogue.

Avant la capture, chaque lancer est comparé aux lancers de la même carte et du même type, y compris ceux des exports précédents. Un lancer est ignoré si son point de départ et son point d’activation présentent chacun un écart maximal de 2 mètres sur X, Y et Z avec ceux d’un même lancer connu. La conversion utilise 0,0254 m par unité du jeu. Les constantes `METERS_PER_GAME_UNIT` et `THROW_GROUP_SIZE_METERS` dans `throw_groups.py` définissent ce seuil. La suppression d’un clip retire sa vidéo de la liste et du radar et conserve les deux positions pour que les prochains imports ignorent ses doublons. Le journal indique les doublons ignorés. [Unités du moteur dans le SDK Valve](https://github.com/ValveSoftware/source-sdk-2013/blob/master/src/public/vphysics_interface.h)

Sur le radar, les repères se regroupent en foyers à 100 %. En zoomant, chaque foyer se divise progressivement. Les niveaux haut et bas restent affichés sur leurs radars respectifs. Le rayon visuel `RADAR_CLUSTER_RADIUS_PX` dans `gallery/gallery.js` règle la densité des repères. Un foyer sélectionné conserve sa liste pendant le zoom et permet de sélectionner ensuite l’un de ses sous-groupes.

Dans **Heatmap**, le mode **Cumulée** montre toutes les activations correspondant aux filtres. Le mode **Timer** montre les activations des **3 dernières secondes**, de **0:00** à **1:55** après la fin du gel. Utilise le curseur ou clique sur **Lire ×5**. Chaque occurrence apparaît à son heure d’activation, y compris les doublons. La constante `HEATMAP_TIMER_WINDOW_SECONDS` dans `gallery/gallery.js` règle la durée de la fenêtre. Les activations estimées ou en dehors de **0:00–1:55** restent visibles dans la vue cumulée.

La vidéothèque compte toutes les occurrences de chaque lancer dans les démos traitées, y compris les doublons ignorés. La moyenne porte sur les parties où le lancer a été observé. Réimporter une démo met à jour son compteur. Le menu **Fréquence** filtre les badges **Rare** (moins de 2), **Commun** (de 2 à 10) et **Très fréquent** (plus de 10). Les seuils `RARE_BELOW` et `COMMON_MAX` dans `gallery/gallery.js` s’appliquent dès l’actualisation de la page. Les clips existants obtiennent une fréquence dès qu’une nouvelle analyse retrouve leur lancer.

Les menus **Équipe** et **Joueur** proposent chacun une recherche. Tu peux choisir une équipe et plusieurs joueurs. Pour qu’un clip apparaisse, il suffit qu’un des joueurs sélectionnés ait effectué ce lancer avec l’équipe choisie. Un doublon peut donc faire apparaître le clip déjà disponible. L’équipe correspond à celle enregistrée dans la démo au moment du lancer. L’identifiant Steam relie les pseudonymes successifs d’un même joueur.

Le menu **Côté** est synchronisé entre les clips et le radar. Choisis **T** ou **CT** pour filtrer les lancers, ou **Les deux** pour retrouver toute la sélection. Un clip peut apparaître des deux côtés si le même lancer a été effectué côté T et côté CT. Avec un côté précis, la heatmap compte uniquement les occurrences qui correspondent aussi aux filtres d’équipe et de joueur.

Pour compléter les anciens clips, relis les démos ou archives d’origine avec `--index-only`. La commande met à jour les équipes, les joueurs, les côtés et les temps de départ et d’activation sans lancer CS2. Avant cette passe, les anciens clips restent filtrables par le pseudonyme du lanceur enregistré dans le clip.

```powershell
python utility_video.py --index-only "match-1.rar" "match-2.dem"
```

Avec Demoparser installé, l’analyse écrit aussi `exports/.round-replays/<identifiant-démo>.json.gz` pour chaque démo. Ce fichier regroupe les positions XYZ à cinq relevés par seconde par round et par SteamID, avec les pseudos et les ticks de début et de fin. Le relevé couvre le round depuis la fin du gel jusqu’à son résultat. Le filtre d’utilitaire et la sélection des clips à générer sont indépendants de ce relevé.

Dans **Joueurs**, sélectionne une carte puis **Rounds 1 à 12** pour superposer les premières mi-temps, ou sélectionne un numéro de round. La heatmap montre les positions des joueurs encore en vie sur les **0,5 dernières secondes**. Les T sont en orange et les CT en bleu. Tu peux lire le déroulé ou déplacer le curseur avec le compte à rebours de **1:55 à 0:00**.

## Erreur HLAE après une mise à jour de CS2

Si CS2 affiche une erreur `AfxHookSource2` comme **Failed to detour DeathMsg functions**, la mise à jour du jeu n’est plus compatible avec HLAE. L’équipe advancedfx publie généralement une correction en quelques heures. Ferme CS2, puis double-clique sur `Mettre à jour HLAE.cmd`. Le script installe la dernière version publiée dans `.local/hlae-<version>`, garde l’ancienne et règle CS Demo Manager sur la nouvelle. Une copie des réglages précédents est enregistrée dans `~/.csdm/`. `python update_hlae.py --check` affiche les versions sans rien installer.

## Compilations 9:16 et POV de la victime

Dans **Nouvel export**, **Top N par score** capture les N lancers distincts les mieux classés de chaque fichier sélectionné. Pour une archive, le classement porte sur toutes ses démos. **Finir dans la POV de la victime** bascule la caméra sur un ennemi juste avant l’activation de la grenade, seulement s’il se trouve à moins de 10 mètres de l’impact. Parmi ces ennemis, le clip prend le plus aveuglé pour une flash, celui qui prend le plus de dégâts pour une HE ou une molotov, sinon le plus proche. Sans ennemi à proximité, le clip reste sur la grenade. La constante `NEAR_DISTANCE` dans `enemy_pov.py` règle cette distance en unités du jeu. **Résolution de capture** règle la taille des nouveaux clips, en 1080p par défaut.

```powershell
python utility_video.py --top 5 --enemy-pov --capture-height 1080 "match.rar"
```

Dans la vidéothèque, **Compilation 9:16** active le mode compilation. La liste de la compilation s’affiche sous **Reproduire ce lancer**. **+ Compilation** sous la vidéo, ou la touche **C**, ajoute ou retire le clip affiché. **Ajouter depuis cette carte** ajoute les meilleurs scores parmi les lancers affichés. Les flèches changent l’ordre, **✕** retire un clip, et un clic sur un clip l’ouvre. La sélection reste quand tu changes de carte ou recharges la page. **Générer la compilation** assemble jusqu’à 30 clips dans l’ordre de la liste. La vidéo fait 1080 × 1920 : l’image du jeu reste entière au centre, sur un fond flouté. Les textes de la vidéo sont en anglais. Le bandeau du haut affiche la carte, l’utilitaire et la zone. Celui du bas affiche le joueur, son équipe et les commandes du lancer. Un badge **ENEMY POV** apparaît quand la caméra passe sur la victime, avec la durée d’aveuglement ou les dégâts subis. Les textes s’animent en style HUD, en police à chasse fixe : la carte et le joueur s’écrivent comme au clavier, la zone se décode lettre par lettre, chaque touche s’allume pendant que le joueur la tient (marche, accroupi, saut…), le clic est dessiné en souris dont le bouton tenu (gauche, droit ou les deux) s’allume en orange, avec une onde au moment du clic, et la barre de couleur clignote quand l’utilitaire éclate. Les touches tenues sont relevées dans la démo à l’export ; pour les clips exportés avant, elles s’allument une seule fois, au lancer. Les compilations sont enregistrées dans `exports/compilations/`, et **Ouvrir le dossier** y donne accès. Pendant la génération, une barre de progression donne l’étape (réenregistrement 1080p dans CS2, puis montage de chaque version), ce qui est en cours (séquence enregistrée par CS2, clip monté), le temps écoulé et une estimation du temps restant de l’étape (`compilation_progress.py`).

La page **Compilations** propose des **Suggestions** : des clips **Pour compilation** d’une même carte, lancés depuis le même endroit (**Même lancer**) ou qui atterrissent au même endroit (**Même cible**), à 5 m près, avec un seul clip par doublon et 6 clips au plus. Filtre par carte, par utilitaire (un seul ou mélangés) et par regroupement. Sur une suggestion, **✕** retire un clip, **＋ Ajouter un clip proche** en ajoute un (les plus proches d’abord), **Supprimer** la masque et **Utiliser** la charge dans la nouvelle compilation sans rien générer. Après **Utiliser**, la suggestion est marquée **✓ Utilisée** avec la date, grisée et rangée après celles à faire ; **Marquer à faire** retire la marque. Une suggestion dont au moins la moitié des clips sont déjà dans une compilation générée est marquée de la même façon, avec le nombre de clips déjà publiés. Le filtre **À faire / Déjà utilisées** les sépare. Une suggestion dont tous les clips sont déjà publiés n’est plus proposée. Les suggestions supprimées ou modifiées sont gardées dans ce navigateur, comme la sélection.

Sur la page **Compilations**, un clic sur un clip de la nouvelle compilation ou d’une suggestion ouvre sa vidéo en premier plan. Les flèches ← → passent au clip précédent ou suivant de la même liste, et **Échap** ou un clic à côté ferme la vidéo. Le réglage **Début à 2 s** de la vidéothèque s’applique aussi.

Les versions par plateforme reprennent les mises en page de l’éditeur (`platform_layouts.py`) : titres placés pour ne pas passer sous l’interface de TikTok, d’Instagram Reels ou de YouTube Shorts, jeu agrandi et rogné sous la barre de vie de CS2, polices Saira Condensed et Rajdhani (fichiers dans `fonts/`, licence OFL). **Générer les 3 versions** crée une vidéo par plateforme dans le dossier de la compilation : `<compilation> TikTok.mp4`, `… Instagram.mp4`, `… YouTube.mp4`. Les trois versions sont montées en même temps, ce qui va environ un quart plus vite qu’une par une. Sur chaque carte de l’historique, **Versions par plateforme** lit une version ou l’affiche dans l’Explorateur ; **Publier ↗** affiche la version de la plateforme, et l’envoi sur YouTube prend la version YouTube. Dans ces versions, le jeu se fige 0,65 s juste avant chaque lancer, zoomé deux fois sur le viseur, pour montrer la lineup ; sur un lancer sauté, il se fige juste avant le saut (pour les clips exportés avant le relevé des touches, l’équipe, le côté et l’appui sur le saut sont relus une fois dans la démo, puis gardés à côté de la capture 1080p ; sans démo, le saut est pris 0,15 s avant le lancer). Les titres continuent et le reste du clip est décalé d’autant. Les réglages sont dans `FREEZE` (`compilation_video.py`). Les compilations faites avant ont un bouton **Créer les 3 versions**, qui réutilise leurs clips 1080p sans relancer CS2. Supprimer une compilation supprime toutes ses vidéos.

## Montages guidés

La page **Montages** crée des vidéos 9:16 avec une voix off, des sous-titres et des effets. Elle est indépendante de **Compilations**. Choisis un modèle, donne un nom, puis suis les étapes :

1. **Lancers** : prends-les dans la vidéothèque. Le joueur, la zone et les touches se remplissent tout seuls.
2. **Tournage** : CS2 filme la vue du joueur, le suivi de l’utilitaire en vol, le placement du joueur et le résultat, sans interface sauf le viseur. Ferme FACEIT avant. **Ajouter au montage** place une prise dans la timeline.
3. **Texte** : une phrase fait un plan. Clique sur un mot pour le colorer, ou entre deux mots pour couper le sous-titre.
4. **Voix** : clique sur « Générer la voix » : VoiceStudio la lit sur ton PC (il démarre tout seul s’il est fermé) et remplace l’ancienne. Ou dépose ton propre `.mp3`. Si tu changes un texte, une alerte te dit de régénérer. Chaque mot est retrouvé sur ton PC, et les plans se calent dessus.
5. **Images** : choisis la prise, glisse l’image pour la cadrer, règle le ralenti et le zoom. **Figer ici**, sous l’aperçu, arrête l’image pendant que la voix finit sa phrase et met la suite dans un nouveau plan.
6. **Effets** : ajoute une mini-carte, des pointillés, des touches, une loupe… puis glisse-les sur l’image. Le « Bandeau Follow » des compilations s’ajoute aussi comme effet : il dure 5 s ou moins (curseur **Durée**), sans le son, même sur les plans suivants, et se glisse en hauteur.
7. **Export** : la vidéo est prête en 2 minutes environ, avec un texte par plateforme.

Tout est enregistré au fur et à mesure dans `exports/montages/`, et **Ctrl+Z** annule. **Enregistrer comme modèle** garde un montage comme point de départ. Dans **Retours**, clique sur un élément et écris ton commentaire : **Copier** prépare la liste à coller dans le chat de Claude. Le skill `.claude/skills/montage` et `montage_tool.py` lui permettent de modifier le même montage.

## Combos d’utilitaires

Un combo, c’est un joueur qui lance au moins deux smokes d’affilée depuis le même endroit, avec au plus 5 secondes entre deux lancers. Les flashs, molotovs et HE lancées au même endroit dans la foulée font partie du combo. Le joueur doit rester à moins de 2 m de l’endroit de son premier lancer, hauteur comprise, à chaque lancer et entre deux lancers : sa position est relue dans la démo avec Demoparser (étape 6). Sans Demoparser, seules les positions des lancers sont comparées. Pendant l’analyse d’un `.dem` ou d’un `.rar`, chaque combo trouvé est enregistré, sans seuil de score. Chaque utilitaire d’un combo reste aussi un lancer normal : il est indexé, classé et capturé comme les autres. Dans **Utilitaire**, **Combos uniquement** ne capture que les combos. Ces réglages se trouvent dans `utility_combos.py` : `COMBO_GAP_SECONDS`, `COMBO_SPOT_UNITS` et `COMBO_MIN_SMOKES`.

Le clip d’un combo commence dans la POV du lanceur, trois secondes avant le premier lancer, et la garde jusqu’au dernier. La caméra ne suit pas les grenades en vol. Une caméra fixe filme les arrivées, de deux secondes avant la première explosion à deux secondes après la dernière. Elle se place en face des trajectoires, de l’autre côté des impacts, et regarde vers le lanceur : les grenades arrivent vers elle. Cet angle est cherché dans la géométrie de la carte. Celle-ci est lue dans les fichiers de CS2 (`maps/<carte>.vpk`) avec 7-Zip, puis gardée dans `exports/.map-geometry/`. L’angle doit voir chaque utilitaire et garder dans le cadre 9:16 tout le nuage d’une smoke et toutes les flammes d’une molotov. Il regarde presque à plat, vers 15°, et ne monte pas à plus de 7,6 m au-dessus de l’arrivée la plus haute : la constante `SHARED_VIEW_MAX_HEIGHT` de `combo_cameras.py` règle ce plafond. Sans angle commun, chaque utilitaire a sa propre vue de haut, en face du lanceur (vue 3/4), de deux secondes avant à deux secondes après son explosion. Sous un toit, la vue descend jusqu’à voir l’utilitaire. Dans la vidéothèque, le filtre **Combo** liste les combos. Le texte sous la vidéo indique leurs utilitaires et la hauteur de l’angle commun. Sur le radar, un trait relie le départ à chaque arrivée.

Après un changement de ces réglages, `recapture_combos.py` réenregistre des combos de la vidéothèque avec les caméras actuelles. La vidéo garde son nom, donc favoris et listes de compilation continuent de la trouver, et ses captures 1080p sont refaites à la prochaine compilation. Indique un combo comme dans l’adresse de la vidéothèque, ou tous les combos d’un export avec `--export`.

```powershell
python recapture_combos.py "spirit-vs-g2-m1-mirage-sxnta2s_/m1-0010-combo.mp4"
```

Dans la liste d’une compilation, chaque élément se déplace avec ↑ ↓, se retire avec ✕, et se désactive avec sa case sans quitter la liste. Le champ sous son nom remplace la zone écrite dans le titre de la compilation, pour cette liste seulement, et pour toutes les parties du même clip. Vide, il garde la zone de la vidéothèque. Un combo ajoute trois éléments :

- **POV combo**, la vue du lanceur pendant ses lancers ;
- **Caméra angle**, ou **Vues 3/4** sans angle commun ;
- **Smokes N · lancers suivis** (**Utilitaires N · lancers suivis** quand le combo mélange les utilitaires), le clip normal de chaque utilitaire, la caméra suivant la grenade en vol, chacun avec sa case (« 1.3 Flash »).

**+ POV**, dans la liste ou sous la vidéo, ajoute la vue du lanceur d’un clip, jusqu’au lancer, comme élément à part. Tu peux par exemple la placer en tête de compilation. **Analyser** relit les démos des clips de la liste. Une démo dont les combos n’ont jamais été cherchés est réimportée pour ses combos seulement, et CS2 enregistre ceux qu’il trouve. Ensuite, chaque clip reçoit, juste après lui et désactivés, la POV du lanceur, sa **POV ennemie** quand un ennemi est vu ou touché, et les combos dont il fait partie, avec la zone tapée sur le clip. La POV ennemie est celle de la capture 1080p du clip : Analyser la lit dans cette capture, ou la cherche dans la démo sans lancer CS2, et la garde dans `exports/.enemy-povs.json`. Le clip du lancer s’arrête toujours avant elle : la POV ennemie n’est dans la vidéo que si elle est cochée dans la liste, comme un segment à part, à placer où tu veux. Un élément désactivé n’est ni enregistré en 1080p ni monté.

## Replays 2D

**Replays** liste toutes les démos dont les positions ont été relevées, y compris les imports précédents. Clique sur un match pour revoir ses rounds sur le radar : joueurs et orientation, points de vie, grenades en vol, smokes et molotovs pendant leur durée réelle, flashes, HE, kills et bombe. **Espace** lance ou met en pause, **←** et **→** reculent ou avancent de 5 secondes, **↑** et **↓** changent de round. Un clic sur un kill revient 3 secondes avant. La molette zoome et le glisser déplace la carte.

Dans **Nouvel export**, le **Type d’import** **Replay uniquement (sans CS2)** crée les replays sans générer de clip. La vidéothèque, l’index des lancers et la liste des démos déjà importées ne changent pas. Une archive BO3 prend moins d’une minute. Demoparser (étape 6) est requis.

**Conserver la démo pour le replay** garde chaque `.dem` analysé dans `exports/.round-replays/<identifiant>.dem`. Une archive `.rar` est conservée démo par démo. Sur le même disque, la copie est un lien physique et n’occupe pas de place tant que l’original existe. La liste affiche l’espace de chaque replay. **Supprimer la démo** libère la démo en gardant le replay. **Supprimer** retire aussi le replay et ses positions de la heatmap Joueurs. Les clips ne changent pas.

Les replays créés avant cette version sont marqués **Simplifié** : positions uniquement, grenades en ligne droite reprises de l’index des lancers, sans kills ni bombe. Si leur démo est conservée, **Mettre à jour** les réanalyse. Sinon, réimporte la démo en **Replay uniquement**. La commande accepte aussi `--replay-only` et `--keep-demo`.

```powershell
python utility_video.py --replay-only --keep-demo "match-1.rar" "match-2.dem"
```

Les copies de travail des démos et les fichiers de capture intermédiaires sont nettoyés automatiquement après chaque capture et en cas d’échec. Si l’application ou le PC s’arrête avant le nettoyage, le prochain export supprime les fichiers temporaires signalés par l’export interrompu. Les `.dem` ou `.rar` d’origine servent aux prochains exports. Les clips restent lisibles depuis leurs MP4.

Dans la vidéothèque, sélectionne un lancer et clique sur **Générer vidéo 9:16**. FFmpeg recadre le centre du MP4 existant en 720 × 1280 en conservant les proportions et le son. Après le rendu, **Ouvrir le dossier** donne accès au MP4. Le nom contient le joueur, la carte, le type d’utilitaire et la date du rendu au format `AAAA-MM-JJ HH-MM`.

Clique sur l’étoile sous la vidéo pour ajouter le clip sélectionné à tes favoris. Les filtres **Favoris** et **À traiter** s’appliquent à la liste et au radar. Un clic sur une tuile marque le clip comme **Vu**. Les états sont enregistrés dans la vidéothèque locale.

**Potentiel favori** affiche les suggestions par score décroissant sur la carte choisie. Le classement apprend de tes favoris, des clips ouverts sans étoile et des refus explicites. Clique sur **Pas potentiel** à côté de **Début à 2 s** pour écarter une suggestion, y compris des prochains classements. Ajouter le clip à tes favoris masque son badge **Potentiel favori**.

Les suggestions ont deux niveaux sur chaque carte, parmi les clips encore ouverts (sans étoile, non écartés, sans doublon en favori) : **Très probable** pour les 10 % les mieux classés, en couleur, puis **Possible** jusqu’à 35 %.

Deux lancers sont des **doublons** quand le lancer et l’activation tombent chacun dans un cube de 2 m. Les imports ignorent déjà les doublons des clips de la vidéothèque. Le filtre **Doublons** liste ceux qui restent, regroupés et favori en tête, pour choisir lequel garder. Le lien **Doublon** sous la vidéo ouvre l’autre clip. Mettre en favori un doublon d’un favori demande de remplacer l’ancien favori, et un doublon d’un favori ne reçoit jamais le badge **Potentiel favori**.

**Pour compilation** marque une bonne lineup (favori ou **Très probable**) qui a eu un effet sur les ennemis, avec les mêmes règles que la vue ennemie : aveuglé au moins 1 s, au moins 5 PV de dégâts, ou un kill aidé par l’utilitaire. Pour une smoke, la lineup suffit. L’effet s’affiche sous la vidéo ; il est enregistré à chaque import, et `python favorite_throw_context.py` le calcule pour les démos importées avant.

Pour actualiser les suggestions après une session de tri, lance `python favorite_suggestions.py` puis actualise la vidéothèque. La commande utilise NumPy, fourni avec l’installation locale de Demoparser à l’étape 6. Par défaut, elle propose les 35 % des clips candidats les mieux classés sur chaque carte, arrondis au clip supérieur. Une smoke, une molotov ou une HE dont le lanceur voit l’arrivée passe presque toujours en bas du classement : tes favoris tombent quasiment tous hors de vue du lanceur (calculé avec la géométrie de la carte). Si tu as les fichiers d’origine, `python favorite_throw_context.py "match-1.rar" "match-2.dem"` enrichit le prochain classement avec les rebonds, le temps dans le round, la vitesse, les dégâts et l’aveuglement des adversaires. Les deux commandes travaillent sur les clips existants et ne lancent aucune capture.

L’URL de la vidéothèque mémorise la carte, le clip, le groupement radar et les filtres. Utilise Retour ou Avancer dans le navigateur pour retrouver une sélection, ou copie l’adresse pour la rouvrir sur ce PC. Active **Potentiel favori** et **À traiter** ensemble pour afficher les suggestions que tu n’as pas encore vues. **Favoris** s’active à la place de ces deux filtres.

Les deux radars, dans la vidéothèque et dans l’éditeur, se zooment à la molette ou par pas de 10 % avec **−** et **+**. Une fois le radar agrandi, fais glisser le fond pour te déplacer. La main ouverte indique que tu peux déplacer la carte et se ferme pendant le glissement.

Dans la liste des lancers, le titre indique le callout à la position d’activation et le joueur apparaît en dessous. Clique sur **Éditer les zones** pour choisir une carte et un niveau, puis sur **Nouvelle zone**. Pose les sommets sur le radar et reclique sur le premier pour fermer le polygone. Sur un tracé fermé ou une zone sélectionnée, fais glisser les sommets, puis clique sur **Enregistrer**. Tu peux aussi renommer ou supprimer la zone sélectionnée. Dans **Superpositions**, glisse la zone sélectionnée et celles qui la chevauchent pour changer leur ordre. La position 1 passe devant les autres et l’ordre est enregistré au dépôt. Lorsqu’une activation est couverte par plusieurs zones, le premier callout de la liste qui la couvre s’affiche. Hors zone, la liste affiche **À définir**. [Guide des callouts sur Steam](https://steamcommunity.com/sharedfiles/filedetails/?l=french&id=2721539148)

Au-dessus de la vidéo, **Modifier la zone** permet d’attribuer un nom à ce lancer. Choisis une zone proposée ou saisis un nom. **Automatique** rétablit le nom calculé à partir des polygones. Le choix manuel est enregistré avec le clip et s’applique au titre et à la liste.

Les commandes détectées autour du lancer s’affichent à droite de **Supprimer**. Les deux boutons colorés indiquent un lancer à mi-puissance. **Console CS2 → Copier** copie la position et la visée à coller dans la console sur la même carte en entraînement (`sv_cheats 1`). Pour un saut, la position copiée correspond au dernier appui au sol lorsqu’il est visible dans la démo.

## Retrouver ou partager une galerie

Les galeries, les MP4, les favoris et les zones de callout sont conservés dans `exports/`. Pour déplacer toute ta vidéothèque vers une autre copie du projet, copie ce dossier en entier. Tu peux aussi indiquer un autre dossier au lancement, par exemple `python utility_app.py --output ../mes-exports`.

Pour partager une galerie individuelle, envoie son sous-dossier complet dans `exports/`. La personne qui la reçoit peut ouvrir son `index.html` pour consulter les clips dans son navigateur. Les exports et les démos restent en dehors du dépôt Git.

## Découpage et radar

Le rendu commence en POV du lanceur trois secondes avant le lancer et suit le projectile jusqu’à son activation. La caméra reste sur l’effet trois secondes. Si la démo ne fournit pas d’événement d’activation, la galerie indique une fin estimée à partir de la disparition du projectile ou du dernier tick observé. Les limites au début et à la fin du fichier peuvent raccourcir un clip.

La caméra suit les positions enregistrées dans la démo avec un recul fixe. Elle peut traverser un mur dans un espace étroit. Les cartes sans radar compatible restent consultables par la liste des lancers.

Les calibrations de `radars.json` et les images du radar proviennent de CS Demo Manager. [Calibrations de CS Demo Manager](https://github.com/akiver/cs-demo-manager/blob/v3.21.0/src/node/database/maps/default-maps.mts)
