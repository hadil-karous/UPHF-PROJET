# A3.4 — Stabilité du point suivi et qualité des estimations

8 novembre 2026 — branche `a3-temporal-plausibility`. Aucun commit ni push.

## Résultat et décision

**Le point suivi reste un centroïde de surface visible, pas un point rigide identifié du véhicule. Les données archivées permettent d'évaluer des variantes temporelles, mais pas de reconstruire une nouvelle référence géométrique stable.**

La baseline reproduit exactement les **148 états** archivés. **16 configurations** ont été comparées sur les mêmes mesures et les mêmes associations. La variante expérimentale pré-définie `cwa_q2` réduit le résidu scalaire de vitesse vis-à-vis de SUMO de **0,954 à 0,662 m/s**, mais augmente le résidu à l'origine de **1,736 à 1,767 m** et dégrade certains résultats de direction, notamment en prédiction. Les essais synthétiques confirment des gains partiels et des compromis.

**Aucune variante n'est promue en production.** Les sources, paramètres et comportements de production A3.3 sont inchangés ; F2MD et ses seuils sont inchangés. Des CPM expérimentaux ont néanmoins été construits pour examiner les effets du gain partiel de vitesse : **38 baseline identiques aux captures, 38 candidats valides, 37 candidats numériquement différents**, tous conservés dans un nouvel espace de test.

Preuves : [stabilite-a34-20261108-195115](stabilite-a34-20261108-195115/), [synthèse vérifiée](stabilite-a34-20261108-195115/summary.json).

## 1. Inventaire et définition des points

[Inventaire avec tailles et empreintes des données principales](stabilite-a34-20261108-195115/analysis-validated/inventory.json).

| Donnée disponible pour `attempt-02` | Contenu et limite |
|---|---|
| 74 fichiers `fusion/frame-*.json` | 126 détections de centroïdes, 148 états suivis, associations piste/acteur, transformations capteur, références monde/géographiques, points géographiques des états et extrémités de vitesse |
| `positions.csv` | 225 lignes, 75 trames, 3 véhicules : positions **CARLA `actor.get_location()`** indexées par `sumo_id`, vitesse scalaire issue de SUMO, temps/trame et erreur de synchronisation |
| `frame-times.jsonl` | Correspondance par trame des horloges CARLA/SUMO |
| 38 traces d'émission / captures CPM | Instantané effectivement lu par Artery, dates, station, octets exacts ; 37 trames de perception distinctes |
| `lidar.ply` | **173 points**, champs x/y/z/I, première sauvegarde d'un capteur **ordinaire `ray_cast` séparé**, sans identifiant d'objet ni trame dans le fichier |
| Images / compteurs ROS | Images ponctuelles et volumes de messages ; aucun nuage complet par trame récupérable dans le JSONL |
| `hero.rou.xml` | Paramètres SUMO, dont longueur configurée **4,5 m** ; ce n'est pas une boîte CARLA mesurée ou une dimension estimée par perception |
| OpenDRIVE aligné | Géoréférence réutilisable hors serveur, vérifiée contre les points géographiques archivés |

Le `Recorder` de `scripts/run_integrated_demo.py` compte les octets des `PointCloud2`, puis retourne **sans sérialiser leur contenu**. FusionDetector archive les centroïdes déjà calculés, pas les points sémantiques ayant servi à chaque moyenne. Les autres PLY disponibles appartiennent à d'autres passages ; ils ne permettent pas de compléter la trame 1210 de ce passage. Le fichier `cpm-first-geonet-btp.bin` est un paquet réseau, pas une donnée LiDAR.

Les boîtes orientées, leurs centres/extents et les dimensions CARLA des **objets suivis** ne sont pas archivés. Le calcul de la référence ego utilise sa boîte connue au moment de l'acquisition, mais la position de référence sauvegardée ne constitue pas une boîte de l'objet détecté.

### Associations réellement établies

- **Explicite :** piste 0 → acteur CARLA 14 ; piste 1 → acteur 15, selon les associations sauvegardées par le tracker.
- **Explicite par ligne CSV :** un `sumo_id` est lié à la position CARLA récupérée par le code de synchronisation. L'identifiant numérique CARLA correspondant n'est cependant pas écrit dans ce CSV.
- **Inféré pour relier les deux archives :** acteur 14 → `hero1`, acteur 15 → `hero2`, par proximité géométrique sur l'ensemble de la séquence. Les médianes précédemment établies sont environ **1,955 contre 9,933 m**, et **1,385 contre 6,377 m** pour les alternatives.

Le dictionnaire numérique CARLA↔SUMO existe au runtime, mais n'est pas archivé pour ce passage. Aucun des deux acteurs suivis ne dispose donc d'un couple numérique CARLA/SUMO directement enregistré et indépendamment vérifiable. Les métriques associant ces deux sources restent conditionnelles à cette inférence ; les IDs d'une autre session ne sont pas réutilisés.

### Point représenté

| Position | Point représenté |
|---|---|
| Détection brute Fusion | Moyenne des points sémantiques **visibles** de l'acteur, transformée au monde par la pose LiDAR de la mesure |
| État Fusion corrigé | Estimation filtrée de cette série de centroïdes par modèle de vitesse constante |
| État Fusion prédit | Propagation du dernier état filtré, sans nouveau centroïde courant |
| Référence de trajectoire CSV | Origine de transformation de l'acteur CARLA ; aucune équivalence avec son centre de boîte n'est supposée |
| Position objet dans le CPM A1 | État suivi exprimé en ENU par rapport à la référence ego avant/basse sauvegardée ; ce changement de repère ne transforme pas le centroïde en centre d'objet |

Le centroïde peut changer sur la surface d'un même véhicule avec l'échantillonnage et la visibilité. Un filtre plus lisse ne crée pas, à lui seul, un point rigidement attaché au véhicule.

## 2. Méthode et métriques

On note `o` l'origine simulée, `c` le centroïde observé, `s` l'état filtré. Pour chaque mesure disponible, la décomposition vectorielle suivante est vérifiée numériquement :

```text
s − o = (c − o) + (s − c)
          géométrie    résidu du filtre à l'observation
```

Les RMSE de ces termes ne s'additionnent pas : leur corrélation importe. Quand une mesure manque, `c` est absent ; aucun centroïde artificiel n'est interpolé pour remplir ce terme.

Les métriques sont planaires XY, dans le même repère monde :

- **Résidu à l'origine** `||s−o||` : indicateur entre points différents, **pas une erreur physique de localisation du centroïde**.
- **Résidu au centroïde** `||s−c||`, sur les 126 mesures : indicateur de lissage/retard, pas une vérité terrain indépendante.
- **Résidu scalaire de vitesse**, sur 146 états après la première observation : différence de norme XY avec la vitesse SUMO. Les points de référence diffèrent encore.
- **Résidu vectoriel**, par rapport à la dérivée centrée des positions d'origine, avec différences unilatérales aux extrémités : approximation descriptive de la vitesse d'origine.
- **Direction**, sur 144 états communs : différence angulaire minimale avec cette dérivée, lorsque sa norme est ≥0,2 m/s et le vecteur estimé non nul. Le masque dépend de la référence, pas d'une estimation faible qu'on pourrait ainsi exclure avantageusement. Ce choix de métrique ne modifie aucun seuil F2MD.

Les phases et âges de piste sont séparés. La coupure descriptive préfixe/suite à 1,9 s ne constitue pas un jeu de validation indépendant. Aucune référence d'origine, dimension ou trajectoire SUMO n'est utilisée comme observation du filtre.

## 3. Baseline et biais géométrique

Le replay utilise les véritables équations du tracker de production, sans CARLA/ROS vivant. La configuration `baseline` reproduit exactement x/y/z, VX/VY/VZ, hits, misses et associations des **148 états**. Les 22 états prédits et 126 observations correspondent au passage A3.3.

Le décalage brut centroïde/origine n'est pas constant :

| Acteur | Mesures | Moyenne X/Y, m | Écart-type X/Y, m | Étendue X/Y, m |
|---|---:|---|---|---|
| 14 | 74 | +0,463 / +1,861 | 0,405 / 0,142 | 0,967 / 0,433 |
| 15 | 52 | +0,271 / +1,175 | 0,596 / 0,342 | 1,495 / 1,434 |

[Données géométriques](stabilite-a34-20261108-195115/analysis-validated/centroid_geometry.json). Ces variations décrivent le point visible par rapport à l'origine simulée. Elles ne démontrent pas le mécanisme optique exact et ne justifient pas de soustraire une constante apprise sur SUMO pour annoncer un centre d'objet.

### Trame 1210 : contribution de la mesure

Pour l'acteur 15, entre les deux centroïdes disponibles de **1208 à 1210** :

- déplacement de l'origine simulée : **0,295 m** ;
- déplacement du centroïde : **1,348 m** ;
- norme du changement de décalage centroïde/origine : **1,056 m**.

À 1210, l'innovation baseline en monde vaut environ **(+0,184 ; −1,264 ; −0,116) m**. La correction est **(+0,094 ; −0,646 ; −0,059) m**, soit **0,653 m horizontalement**. L'absence de mesure à 1209 ne fabrique pas ce saut ; une nouvelle observation le produit à 1210, puis l'état est prédit à 1211.

La variante `cwa_q2` réduit cette correction à environ **(+0,032 ; −0,386 ; −0,036) m**, soit **0,388 m horizontalement**, mais le résidu à l'origine à cette trame **augmente de 1,660 à 1,947 m**. Réduire une correction n'est donc pas une preuve d'amélioration de la position représentée. [États, mesures et corrections pour toutes les variantes](stabilite-a34-20261108-195115/analysis-validated/frame-1210.json).

**Établi :** changement géométrique de la série observée et contribution numérique du filtre. **Non établi :** point physique stable correspondant, couverture visible exacte, cause d'occlusion et covariance physique de cette observation.

## 4. Variante expérimentale et paramètres étudiés

Le module [experiments/tracker_a34.py](../../experiments/tracker_a34.py) est isolé : FusionDetector de production ne l'importe pas. Il conserve le même type de mesure, le même point suivi et les équations de mise à jour, mais permet de comparer Q, R, P initiale et une covariance de processus dépendant de `dt`.

Les associations piste→acteur sont **figées à celles de l'archive** pour toutes les variantes. Cette méthode isole le filtrage ; elle ne valide pas une nouvelle association automatique en scène ambiguë.

Baseline : `Q=0,1 I` ajouté à chaque prédiction, `R=0,5 I`, `P0=10 I`. Dans le modèle continu de bruit blanc d'accélération, les blocs sont :

```text
Q(dt) = q × [[dt³/3 I, dt²/2 I],
             [dt²/2 I, dt I]]
```

`q` est une densité spectrale en m²/s³ ; elle n'a pas la même signification que le coefficient diagonal de Q legacy. Le candidat **q=2**, déclaré avant le replay, reprend uniquement le taux nominal de variance de vitesse legacy `0,1/0,05`. Cela ne reproduit pas le bruit de position legacy et ne calibre pas physiquement l'accélération. Aucune covariance n'est convertie en confiance ASN.1.

Les 16 configurations ont été rejouées sur les mêmes entrées :

| Configuration | Paramètre modifié | RMSE origine, m | RMSE vitesse scalaire, m/s | MAE direction, ° |
|---|---|---:|---:|---:|
| baseline | Q legacy 0,1 ; R 0,5 ; P0 10 | 1,736 | 0,954 | 16,962 |
| legacy_q001 | Q legacy 0,01 | 1,860 | 1,054 | 13,770 |
| legacy_q05 | Q legacy 0,5 | 1,707 | 0,977 | 23,624 |
| legacy_r025 | R 0,25 | 1,716 | 0,933 | 17,966 |
| legacy_r1 | R 1 | 1,766 | 0,992 | 16,415 |
| legacy_p1 | P0 1 | 1,748 | 1,089 | 20,627 |
| legacy_p100 | P0 100 | 1,731 | 1,087 | 14,759 |
| cwa_q025 | Q(dt), q 0,25 | 1,899 | 0,922 | 13,507 |
| cwa_q1 | Q(dt), q 1 | 1,802 | 0,735 | 14,789 |
| **cwa_q2** | **Q(dt), q 2** | **1,767** | **0,662** | **15,896** |
| cwa_q4 | Q(dt), q 4 | 1,739 | 0,609 | 17,400 |
| cwa_q16 | Q(dt), q 16 | 1,703 | 0,564 | 22,072 |
| cwa_r025 | q 2 ; R 0,25 | 1,738 | 0,633 | 16,727 |
| cwa_r1 | q 2 ; R 1 | 1,804 | 0,732 | 15,533 |
| cwa_p1 | q 2 ; P0 1 | 1,772 | 0,669 | 18,151 |
| cwa_p100 | q 2 ; P0 100 | 1,764 | 0,914 | 14,228 |

[Comparaison complète, effectifs, acteurs, phases, âges et percentiles](stabilite-a34-20261108-195115/analysis-validated/parameter-comparison.json). Les écarts à l'origine sont des résidus de points différents, et non des erreurs physiques validées. Les configurations ne sont pas sélectionnées sur un nombre d'alertes ; aucun sweep de seuil F2MD n'est exécuté.

### Compromis du candidat pré-déclaré

| Indicateur global | Baseline | cwa_q2 |
|---|---:|---:|
| RMSE résidu à l'origine | 1,736 m | 1,767 m |
| RMSE résidu à l'observation de centroïde | 0,366 m | 0,442 m |
| RMSE résidu scalaire de vitesse | 0,954 m/s | 0,662 m/s |
| RMSE résidu vectoriel de vitesse | 1,070 m/s | 0,949 m/s |
| MAE direction | 16,962° | 15,896° |

Le résidu scalaire diminue d'environ **30,6 %**, mais l'écart à l'observation augmente et la position d'origine ne s'améliore pas. L'écart au centroïde n'est pas à lui seul une mesure de précision : un lissage peut légitimement s'écarter d'une observation bruitée. Ici, les données ne permettent pas de séparer proprement bruit, changement du point visible et biais géométrique.

Les résultats dépendent des phases :

| Phase | Baseline : vitesse RMSE / direction MAE | cwa_q2 : vitesse RMSE / direction MAE |
|---|---|---|
| Mise à jour par mesure, 124 états | 0,861 m/s / 16,953° | 0,580 m/s / 15,362° |
| Prédiction, 22 états | 1,366 m/s / 17,013° | 1,007 m/s / **18,854°** |

La direction en prédiction se dégrade malgré le gain scalaire. Pour les pistes de moins de 0,5 s, le résidu scalaire passe aussi de **0,299 à 0,343 m/s** ; à partir de 1,5 s, il passe de **1,152 à 0,777 m/s**. L'effet de P0 sur l'initialisation ne peut pas être résumé par une moyenne globale.

La coupure descriptive à 1,9 s donne un résidu scalaire baseline/candidat de **0,630/0,498 m/s** au début, **1,176/0,783 m/s** ensuite. Le résidu à l'origine augmente dans les deux parties. Ces observations ne constituent ni une validation indépendante, ni une sélection statistiquement robuste de paramètres.

## 5. Tests synthétiques et capacité à distinguer une incohérence

Les scénarios analytiques emploient un **point de référence connu**, contrairement au centroïde/origine du corpus réel : droite uniforme et cercle de rayon 8 m à 0,2 rad/s, bruit d'observation synthétique de 0,08 m, pas alternés 25/50/75 ms et mesures manquées. Les statistiques ci-dessous excluent la première seconde, selon une règle fixée avant comparaison. Les mêmes observations et graines sont utilisées pour tous les filtres.

| Trajectoire synthétique | Filtre | RMSE position | RMSE vecteur vitesse | MAE direction |
|---|---|---:|---:|---:|
| Droite | Baseline | 0,0670 m | 0,1135 m/s | **0,848°** |
| Droite | cwa_q2 | **0,0530 m** | **0,0773 m/s** | 1,144° |
| Courbe | Baseline | 0,0637 m | 0,3192 m/s | 10,986° |
| Courbe | cwa_q2 | **0,0534 m** | **0,1654 m/s** | **5,168°** |

Le candidat est prometteur sur la courbe synthétique, mais la direction sur droite est moins bonne. Un q très faible favorise la droite et retarde davantage la courbe ; un q élevé rend le suivi plus réactif mais augmente certains écarts angulaires. Ces données artificielles ne calibrent pas le bruit du capteur réel.

Un déplacement synthétique de mesure de **20 m par rapport à la prédiction** conserve une innovation d'environ 20 m, contre un maximum inférieur à environ 0,43 m pour les cas normaux testés. Aucun écrêtage ou verdict « fiable » n'est ajouté : cette incohérence reste inspectable dans les diagnostics. Il s'agit d'une distinction de signaux d'essai, pas d'un nouveau contrôle F2MD ou d'un taux de détection d'attaques. [Mesures détaillées des essais synthétiques](stabilite-a34-20261108-195115/analysis-validated/synthetic-comparison.json).

## 6. Reconstruction expérimentale des CPM

Le gain partiel observé en vitesse a motivé une reconstruction **isolée** du candidat, pour vérifier les conséquences sur les valeurs transmises, sans promouvoir ses paramètres.

Le client CARLA existant a été copié en lecture depuis le conteneur ROS arrêté, avec ses bibliothèques embarquées. Un conteneur outil lance seulement Python et **`carla.Map` hors serveur**, sans `carla.Client`, sans connexion réseau, sans nœud ROS et sans simulation de capteurs. L'OpenDRIVE aligné reproduit **370 échantillons monde→géographique**, avec des différences nulles sur latitude, longitude et altitude. Aucune projection ajustée sur les références SUMO n'est inventée. [Vérification de projection](stabilite-a34-20261108-195115/offline-map-validation.json).

Les points filtrés baseline et candidats, ainsi que les extrémités de vitesse, sont transformés par cette même API, puis convertis en ENU avec le contrat A1. Dates, références ego, classes, IDs et ordre des objets restent ceux des traces initiales. Les confiances non calibrées restent indisponibles ; dimensions, accélérations et informations capteurs absentes ne sont pas créées.

Résultats avec les vraies bibliothèques Vanetza :

- **38/38 baseline identiques** aux octets UPER historiques ;
- **38/38 candidats encodés, décodés et valides** ;
- **37 paquets candidats changés**, le premier gardant les positions initiales et la vitesse inconnue ;
- identifiants et deltas temporels conservés, aucun P/Q/R/NIS converti en confiance ASN.1.

[Comparaison des objets décodés](stabilite-a34-20261108-195115/cpm/comparison.json), [différences numériques](stabilite-a34-20261108-195115/cpm/decoded-differences.json), [commande de compilation et régressions](stabilite-a34-20261108-195115/cpm/manifest.json).

Exemple décodé, trame **1211**, objet **1** :

| Champ | Baseline | cwa_q2 |
|---|---:|---:|
| X / Y / Z | −2,90 / −12,35 / 0,80 m | −2,89 / −12,08 / 0,82 m |
| VX / VY | −0,25 / −2,40 m/s | −0,39 / −2,86 m/s |
| Delta de mesure | −110 ms | −110 ms |

Les nouveaux paquets sont sous `cpm/`, les captures historiques ne sont pas remplacées. Cette reconstruction valide le contrat et les changements de valeurs, **pas la précision physique du candidat ni ses performances de détection F2MD**.

## 7. Code, tests et limites de validation

Ajouts : variante [tracker_a34.py](../../experiments/tracker_a34.py), comparaison [stability_a34.py](../../scripts/cpm/stability_a34.py), tests synthétiques, outils de projection/fixtures/encodage et wrapper de reproduction. **Aucun fichier de production FusionDetector, contrat de perception ou qualité A3.3 n'est modifié à cette étape.** Leurs empreintes sont comparées à A3.3 ; les sources et binaires F2MD sont également inchangés. [Synthèse et contrôle des empreintes](stabilite-a34-20261108-195115/summary.json).

**28 tests Python réussis** : les 21 tests A1/A3.3 et 7 nouveaux tests vérifiant la reproduction exacte du filtre legacy, les unités/blocs/corrélations de Q(dt), sa composition entre intervalles inégaux, les prédictions sans mesure, les trajectoires courbes à pas variable, la visibilité des grandes innovations et le rejet d'intervalles invalides. [Résultat](stabilite-a34-20261108-195115/tests/python-tests.json), [journal](stabilite-a34-20261108-195115/tests/python-tests.log).

Les **26 assertions A2, 103 A3 et 132 de calibration** sont réexécutées sur le F2MD existant. Les fixtures incohérentes restent détectées par ces contrôles inchangés. Seul un utilitaire de test ASN.1 a été compilé ; aucun composant ni aucune image de production n'est reconstruit.

Les deux premiers lancements de l'outil de projection ont échoué faute du package client dans l'image de base, puis de sa bibliothèque PNG embarquée. Le package **déjà présent** dans le conteneur arrêté et son répertoire `carla.libs` ont été copiés dans les nouvelles preuves ; le troisième lancement réussit. Aucun paquet n'a été téléchargé ou installé dans les images originales. Ces échecs d'environnement ne sont pas des erreurs du tracker ou de projection.

**Non exécutés :** nouvelle acquisition CARLA/ROS, association automatique du candidat en ligne, trajectoires d'autres classes, calibration physique indépendante, replay radio des CPM candidats et réactivation distance/FoV ou Kalman F2MD. Un nouveau scénario Artery/SUMO n'est pas nécessaire pour mesurer ces erreurs d'estimation ; il ne résoudrait pas le manque de référence géométrique. Les gains et régressions sont évalués sur les états et les valeurs, sans se limiter à compter des alertes.

## 8. Recommandation et données supplémentaires

**Priorité : acquisition ciblée pour stabiliser la définition du point, puis poursuite du tracker expérimental. Ne pas passer directement à distance/FoV.** Les données actuelles suffisent pour montrer les compromis temporels, mais pas pour récupérer un centre de boîte ou une autre ancre rigide sans utiliser la référence de validation comme mesure.

L'acquisition suivante devra archiver, dans la même trame :

1. Les points du **LiDAR sémantique réellement utilisé** : XYZ, `object_idx`, tag sémantique, et champs disponibles tels que `cos_inc_angle`, avec temps et pose capteur.
2. Le dictionnaire numérique CARLA↔SUMO, les transformations et vitesses d'acteur ; des boîtes/centres/extents de simulation pour la **validation**, distincts des entrées autorisées du détecteur.
3. La définition du point de référence choisi, ses changements de visibilité, les mesures manquées et les innovations ; aucune transformation arbitraire d'un centroïde en centre par soustraction d'un biais appris sur SUMO.
4. Des séquences distinctes : droites, courbes, arrêt/démarrage, occultations et pas variables, pour estimer puis vérifier séparément les paramètres de bruit et les erreurs du point représenté.

La géoréférence disponible suffit déjà à la conversion testée ; ce sont surtout les **mesures sémantiques complètes, la géométrie d'objet et les associations explicites** qui manquent. Une prochaine simulation devra être limitée à cette collecte et expliquée avant changement du pipeline ; aucune collecte nouvelle n'est lancée ici. Une référence de simulation mieux définie restera une référence interne, pas une vérité terrain physique indépendante.

La variante continue est conservée comme piste de travail, pas comme correction validée de production. La préparation effective de distance/FoV et des confidences Kalman F2MD reste prématurée tant que point représenté, couverture et incertitudes ne sont pas qualifiés.

## 9. Reproduction et préservation

Depuis `D:\ExFMD-CP`, branche A3, Docker et conteneurs préparés disponibles :

```powershell
.\scripts\cpm\run-a34-stability.ps1

# Nouveau dossier explicitement nommé :
.\scripts\cpm\run-a34-stability.ps1 -Case stabilite-a34-reproduction-001
```

Le script refuse un dossier existant, conserve les sources de production, exécute tests/replays, utilise un conteneur outil hors serveur pour la projection et l'image Artery isolée pour le seul encodage de test. Il rétablit l'état arrêté du builder qu'il démarre. Les étapes ont été réellement exécutées séparément ; le wrapper a été vérifié syntaxiquement sans refaire inutilement toute la comparaison. [Sources archivées](stabilite-a34-20261108-195115/source-hashes.json).

**2499 fichiers antérieurs vérifiés inchangés**, dont les preuves A1/A2/A3. [Préservation des fichiers](stabilite-a34-20261108-195115/preservation-after.json), [conteneurs existants](stabilite-a34-20261108-195115/container-preservation.json). Les images originales sont conservées. Les conteneurs outils sont arrêtés ; CARLA, ROS et les conteneurs des autres projets sont restés dans leur état initial. Aucun scénario d'attaque, aucun commit ni push.
