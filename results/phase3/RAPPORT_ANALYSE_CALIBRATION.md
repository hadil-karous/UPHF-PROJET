# A3 — Analyse des dépassements et calibration temporelle

8 novembre 2026 — branche `a3-temporal-plausibility`, modifications locales, sans commit ni push.

## Résultat

**Les 40 occurrences initiales sont toutes reliées aux mesures archivées. Deux défauts confirmés ont été corrigés : le recomptage temporel d'une mesure rejetée puis réémise, et le remplacement silencieux des paramètres d'accélération par les capacités du récepteur.**

Sur les mêmes paquets, les occurrences passent de **40 à 38** après la seule correction des répétitions, puis à **24** avec la politique NED restaurée : **6 vitesse, 12 direction, 6 position/vitesse**. Les deux configurations ont été vérifiées dans le véritable F2MD, en Artery/SUMO. **Cette réduction de 40 % porte sur des occurrences de dépassement ; ce n'est pas une mesure de réduction des faux positifs ni une validation de précision de détection.**

Preuves nouvelles : [calibration-20261108-190113](calibration-20261108-190113/). [Synthèse chiffrée](calibration-20261108-190113/calibration-summary.json). Les preuves A1/A2/A3 antérieures sont conservées.

## 1. Traçabilité des 40 occurrences

Le [JSON exhaustif](calibration-20261108-190113/analysis-final/exceedances-linked.json) contient, pour chaque occurrence : récepteur, station, ID, index du paquet, SHA-256, trame courante et antécédent accepté, temps CARLA/SUMO, état Fusion, détection brute lorsqu'elle existe, prédiction, innovation, correction de filtrage, référence simulée et fichiers sources. Le [CSV consultable](calibration-20261108-190113/analysis-final/exceedances-linked.csv) reprend les identifiants et les valeurs principales.

Station émettrice **88** ; récepteurs **158 et 229**. Chaque comparaison source produit ici deux observations radio. Les 40 occurrences représentent **20 comparaisons source**, mais seulement **19 couples uniques trame/piste/contrôle**, une mesure rejetée de la dernière trame étant réémise.

| Contrôle initial | Trames CARLA / piste | Occurrences, deux récepteurs compris |
|---|---|---:|
| Vitesse | 1157 / piste 1 | 2 |
| Vitesse | 1211, 1213, 1215 / piste 1 | 6 |
| Vitesse | 1217 / pistes 0 et 1 | 4 |
| Vitesse | 1219, 1221, 1223 / piste 1 | 6 |
| Vitesse | 1225 / piste 1, captures **36 et 37** | 4 |
| Direction | 1161, 1163, 1165 / piste 0 | 6 |
| Direction | 1183, 1185, 1187 / piste 1 | 6 |
| Position/vitesse | 1211, 1213, 1215 / piste 1 | 6 |
| **Total** | | **40** |

Les pistes restent associées aux acteurs CARLA **0 → 14**, **1 → 15**, selon `source_object_id` sauvegardé. Les correspondances SUMO **14 → hero1**, **15 → hero2** sont déduites géométriquement, car le dictionnaire explicite CARLA/SUMO n'est pas archivé : distances médianes centroïde/origine de **1,955 m contre 9,933 m**, et **1,385 m contre 6,377 m** pour les alternatives. Cette association est fortement soutenue par la géométrie, mais demeure une inférence.

Les références sont les positions et vitesses SUMO archivées dans `attempt-02/positions.csv`. Elles constituent une référence **interne au simulateur**, différente du centroïde visible suivi ; elles ne sont pas une vérité terrain physique indépendante.

## 2. Causes établies et causes encore incertaines

### Mesures et suivi

Le véritable code `FusionDetector._update_trackers` a été rejoué, sans CARLA/ROS, sur les centroïdes archivés des **74 trames**. Les six composantes d'état de chaque piste sont comparées à chaque trame : **écart maximal nul** entre le replay et les états sauvegardés. Il s'agit d'une reproduction du calcul du tracker, pas d'une nouvelle acquisition de perception. [Diagnostic complet](calibration-20261108-190113/analysis-final/tracker-diagnostics.json), [résumé](calibration-20261108-190113/analysis-final/summary.json).

Les faits observés sont les suivants :

| Groupe initial | En prédiction à la trame signalée | Correction maximale de position dans l'intervalle | Référence simulée |
|---|---:|---:|---|
| 22 vitesse | 18 | **0,653 m** | Accélération scalaire entre **0,416 et 1,500 m/s²**, sous la limite native 1,6 m/s² |
| 12 direction | 6 | **0,352 m** | Changement de direction du mouvement de l'origine simulée inférieur à **0,011°** pour ces comparaisons |
| 6 position/vitesse | 6 | **0,653 m** | Origine du véhicule et centroïde suivi ne présentent pas le même déplacement |

**30/40 occurrences** couvrent des pas de prédiction et **40/40** couvrent une correction de position du tracker supérieure à 10 cm. Ces comptes incluent les deux récepteurs et les réémissions ; ils ne représentent pas 40 expériences indépendantes.

Une prédiction seule ne modifie pas VX/VY dans ce modèle à vitesse constante. Lorsqu'une trame signalée est prédite, le saut peut provenir d'une **mise à jour LiDAR intermédiaire** entre deux CPM. Les diagnostics la retrouvent effectivement. Les corrections de filtre et les déplacements du centroïde relativement à la pose simulée sont mesurés ; la cause optique précise de ces déplacements — occlusion, échantillonnage de la surface visible, etc. — n'est pas démontrée, faute de nuages de points complets par trame.

Le démarrage avec vitesse initiale inconnue, puis l'estimation par Kalman, contribue aux premiers changements de vitesse/direction. Le modèle utilise notamment `Q=0,1 I`, `R=0,5 I` et une covariance initiale `10 I`. Ce sont des paramètres du modèle, **pas des incertitudes capteur calibrées** pouvant être injectées telles quelles dans les confiances ASN.1. Aucun paramètre FusionDetector n'a été modifié à cette étape.

### Temps, repères et quantification

- Les **73 intervalles capteurs** valent tous **0,050000000745 s**. Les CPM échantillonnent ce suivi à environ 100 ms ; plusieurs mises à jour capteur peuvent donc intervenir entre deux messages. Les intervalles de cohérence restent calculés depuis les mesures acceptées, et peuvent s'allonger après rejet.
- Les dates sont reliées par trame et SHA-256, avec l'époque Artery historique. Aucune division entière résiduelle, erreur de signe ou confusion entre horloge murale et horloge de simulation n'est confirmée dans ces cas.
- Le changement maximal de lacet du capteur sur les intervalles étudiés est **0,000642°**. Les vitesses sont en ENU sol ; ce faible changement ne peut expliquer les écarts de direction de l'ordre de 11 à 33°. La reconstruction des états depuis les coordonnées monde et géographiques est déjà étayée par A1.
- Les métriques non quantifiées comparées restent au-dessus des bornes initiales ; l'arrondi centimétrique seul n'explique pas les occurrences. Pour la position, le diagnostic monde est une comparaison supplémentaire, sans annoncer une géoréférence physiquement parfaite.

### Paramètres et dépendance à l'historique

`F2MD_CPFacility::initialize` remplaçait les limites NED **3 / 4,5 m/s²** par `getAccel(receiver)+0,1` et `getDecel(receiver)+0,1`, soit **1,6 / 4,6** ici. Il s'agit d'un **défaut démontré de propagation de configuration** : la politique choisie ne pouvait pas être appliquée. Cela ne prouve pas que 3 m/s² est le seuil physique optimal pour ces estimations.

Les bornes de direction et de position réellement utilisées étaient **90°/s et 3 m/s**. Le header C++ propose 4 m/s par défaut pour cette dernière tolérance, mais le NED la fixe à 3 : les journaux d'exécution font foi.

Un rejet empêche volontairement de remplacer l'antécédent valide. Cela peut produire plusieurs dépassements successifs comparés à la même référence. Cet effet est explicable et conservé ; accepter un état incohérent uniquement pour faire baisser le compteur serait incorrect.

### Ce qui n'est pas démontré

Aucune occurrence n'est automatiquement qualifiée de faux positif. Les traces démontrent des divergences entre certaines **estimations de perception** et la référence interne du simulateur. Elles ne démontrent ni une attaque, ni la précision physique des centroïdes, ni la covariance de vitesse, ni un taux de faux positifs en conditions réelles. Les causes établies et les réserves figurent dans chaque ligne du JSON, avec les états et les références utilisées.

## 3. Deux corrections C++ limitées aux défauts confirmés

Les [constats avant correction](calibration-20261108-190113/DEFAUTS_CONFIRMES.md) et [sources initiales](calibration-20261108-190113/before-sources/) sont conservés.

1. **Répétitions après rejet — `TemporalPlausibility.h`.** Une mémoire de mesures examinées, indexée par récepteur/station/ID/instant complet, est séparée de l'historique accepté. Une réémission identique devient `non_evaluable`, jamais `passed`. Le premier dépassement reste présent. Un contenu différent au même instant est signalé comme répétition conflictuelle. Les mesures futures/anciennes n'empoisonnent pas cette mémoire ; les exceptions annulent également ses modifications. Rétention inchangée, purge à la réception suivante, plafond explicite de **131072 observations** avec erreur technique au dépassement.
2. **Configuration — `F2MD_CPFacility.cc`.** En mode A3 R2, les limites configurées d'accélération/décélération sont conservées. Hors A3, l'ancien comportement est conservé. **L'initialisation et la formule de vitesse A2 ne changent pas**, notamment `maxSpeed + 0,1 = 4,1 m/s` dans le scénario natif.

Les formules de cohérence, les marges de quantification, les unités, les repères et les mécanismes d'historique A3 restent inchangés. Aucun lissage, suppression générale des prédictions ou remplacement d'une absence par zéro n'a été ajouté. Kalman F2MD et distance/FoV restent désactivés.

La séparation algorithmique est vérifiée sur la dernière trame **1225**, piste **1** : le dépassement à la capture **36** est conservé avec les anciens seuils ; sa répétition à la capture **37** n'est plus comptée à nouveau, pour chacun des deux récepteurs. L'antécédent accepté n'est pas remplacé par ce rejet. D'où **40 → 38**, sans augmenter aucun seuil.

## 4. Seuils étudiés et politique provisoire retenue

Les variantes utilisent le même corpus et les mêmes informations de provenance, avec un historique neuf par configuration. Les sept politiques sont rejouées par le **véritable `CpmChecks` lié à F2MD**, avant et après la correction de répétition.

| Configuration | Accél. / décél., m/s² | Direction, °/s | Tolérance position/vitesse, m/s | Avant correction des répétitions | Après | Vitesse / direction / position après |
|---|---:|---:|---:|---:|---:|---:|
| Politique native A3 initiale | 1,6 / 4,6 | 90 | 3 | 40 | **38** | 20 / 12 / 6 |
| **NED restauré, retenu provisoirement** | **3 / 4,5** | **90** | **3** | 24 | **24** | **6 / 12 / 6** |
| Défauts du header | 3 / 4,5 | 90 | 4 | 22 | 22 | 6 / 12 / 4 |
| Sensibilité direction | 3 / 4,5 | 120 | 4 | 14 | 14 | 6 / 4 / 4 |
| Sensibilité direction | 3 / 4,5 | 180 | 4 | 10 | 10 | 6 / 0 / 4 |
| Variante large | 6 / 6 | 120 | 4 | 8 | 8 | 0 / 4 / 4 |
| Contrôle volontairement très permissif | 10 / 10 | 360 | 10 | 0 | 0 | 0 / 0 / 0 |

Preuves : [avant](calibration-20261108-190113/sweep-before/summary.json), [après](calibration-20261108-190113/sweep-after/summary.json), fichiers d'index et de contrôle détaillés dans les mêmes dossiers.

**Justification du choix :** restaurer la politique NED existante corrige une configuration effectivement ignorée, au lieu d'ajuster une limite au maximum observé. Les paramètres 3/4,5 ne sont pas estimés depuis les cas à faire disparaître. La direction reste à 90°/s : les résidus suggèrent un besoin de qualification de l'incertitude de vitesse et des transitoires du tracker, pas une preuve qu'un seuil global de 120 ou 180 serait approprié. La tolérance position/vitesse reste à 3 m/s : 4 est une alternative existante étudiée, mais les seules données présentes ne permettent pas d'en valider le budget d'erreur physique.

La configuration produisant zéro n'est **pas retenue**. Le fait de supprimer des observations ne démontre pas qu'elles étaient injustifiées. Les variantes larges servent à montrer la sensibilité des résultats aux paramètres.

Les sweeps recalculent l'historique après chaque décision. Une comparaison supplémentaire applique chaque politique aux **40 paires initiales figées** (`fixed_original_40_pairs_retained` dans les résultats après), pour distinguer la nouvelle borne des effets de changement d'antécédent. Les effets des deux corrections ne sont donc pas additionnés artificiellement : **40 → 38 à seuils constants**, puis **38 → 24** dans le replay avec la politique restaurée.

À titre de contrôle descriptif, la séquence est scindée vers **1,9 s** : 14 occurrences en première partie et 24 en seconde pour le code corrigé avec anciens seuils ; **12 et 12** avec la politique retenue. Ce découpage d'une seule séquence corrélée n'est pas un jeu indépendant de validation.

## 5. Exemples numériques et cas restants

- **Trame 1157, piste 1** : vitesse décodée **0,580517 → 0,882950 m/s** en 100 ms. Variation **0,302433 m/s** ; borne initiale **0,174142**, borne restaurée **0,314142**. Le contrôle passe avec la politique configurée. La référence SUMO indique une accélération scalaire de **1,5 m/s²** ; le tracker présente une mise à jour de son estimation. Ce constat soutient un effet d'estimation/configuration, sans établir une précision physique.
- **Direction, trames 1161/1163/1165, piste 0** : les écarts viennent des états suivis et persistent sans arrondi. Les poses simulées correspondantes indiquent un mouvement presque rectiligne, tandis que l'estimation de vitesse tourne pendant les mises à jour. Ces dépassements sont **conservés**, faute de covariance calibrée permettant de justifier une autre borne.
- **Trame 1211, piste 1** : déplacement **0,862529 m**, borne **0,591299 m** en 100 ms ; variation de vitesse **0,543628 m/s**, borne restaurée **0,314142**. La trame courante est prédite, mais une mise à jour intermédiaire du tracker a corrigé sa position jusqu'à **0,653 m** dans l'intervalle. La prédiction finale seule n'explique pas ce saut. Les deux contrôles restent en anomalie.

Après correction et politique retenue, les 24 occurrences restantes correspondent, pour chacun des deux récepteurs, aux mêmes familles :

| Contrôle restant | Trames / piste | Total |
|---|---|---:|
| Direction | 1161, 1163, 1165 / piste 0 ; 1183, 1185, 1187 / piste 1 | 12 |
| Vitesse | 1211, 1213, 1215 / piste 1 | 6 |
| Position/vitesse | 1211, 1213, 1215 / piste 1 | 6 |

Leur [inventaire natif](calibration-20261108-190113/native-20261108-181019-177625/anomalies.json) et les [transitions par cas original](calibration-20261108-190113/calibration-summary.json) permettent de vérifier précisément ce qui demeure et ce qui n'excède plus les seuils.

## 6. Tests exécutés et absence de régression

**26 assertions A2, 103 A3 et 132 de calibration passent**, liées aux bibliothèques réelles Vanetza/Artery et au module F2MD recompilé. [Tests et manifeste](calibration-20261108-190113/build/manifest.json), [résultats de calibration](calibration-20261108-190113/build/test_calibration.json).

Les nouveaux tests vérifient le maintien du premier dépassement, la répétition d'un rejet après réémission ou interposition d'un autre objet, le conflit au même instant, la conservation de l'état accepté, l'expiration du cache et le rollback sur erreur technique. Dans **les sept configurations**, ils vérifient aussi des incohérences synthétiques évidentes : variation de vitesse de **19 m/s en 100 ms**, décélération inverse, changement de direction de **90° en 100 ms**, saut de **20 m en 100 ms**. Les contrôles restent actifs ; un cas signé cohérent à **1,5 m/s²** passe. Ces fixtures synthétiques ne sont ni des acquisitions réelles ni des scénarios AddObj/DropObj. Leur détection ne garantit pas la sensibilité à de petites incohérences.

Le corpus A1 est rejoué dans l'ordre temporel avec sa provenance ; la comparaison A2 reste exacte pour **76 messages et 150 évaluations de vitesse**, dont **74 évaluations** dans le chemin A3 du corpus A1. [Résultat du corpus](calibration-20261108-190113/recorded/summary.json).

Deux passages **Artery/SUMO de 4,5 s simulées** ont ensuite été exécutés, sans CARLA/ROS :

| Résultat réel | Code corrigé, anciens seuils | Politique NED restaurée |
|---|---:|---:|
| Temps mural | 9,60 s | 2,88 s |
| CPM émis / reçus / contrôlés | 38 / 76 / 76 | 38 / 76 / 76 |
| Appels facility / contrôles temporels | 76 / 76 | 76 / 76 |
| Occurrences temporelles | **38** | **24** |
| Vitesse A2 | 148 réussites, 4 non évaluables | Identique |
| Erreurs techniques / conversions rejetées | 0 / 0 | 0 / 0 |
| Décisions natives identiques au recalcul F2MD | 76 / 76 | 76 / 76 |
| Observations objet/trame/historique vérifiées | 152 | 152 |
| États initialisés / mis à jour / rejetés | 4 / 112 / 36 | 4 / 126 / 22 |

Les **36 résultats de vitesse des 20 réceptions natives A2 antérieures** concordent également dans chaque passage. La vitesse native reste à **4,1 m/s**, initialisation A2 inchangée. La cartographie mémoire confirme le chargement du nouveau F2MD et du core A1, sans module F2MD original concurrent. La bibliothèque testée porte l'empreinte **`1d18655c07c943b0514d2453d139eb1b004329edcefe09a3bd05193d5557e229`**.

Preuves : [passage anciens seuils](calibration-20261108-190113/native-20261108-180852-826168/result.json), [sa vérification](calibration-20261108-190113/native-20261108-180852-826168/verification.json), [passage retenu](calibration-20261108-190113/native-20261108-181019-177625/result.json), [sa vérification](calibration-20261108-190113/native-20261108-181019-177625/verification.json). Les paramètres demandés sont comparés aux paramètres réellement journalisés : leur propagation est désormais vérifiée dans le composant exécuté.

## 7. Reproduction, préservation et limites

Depuis `D:\ExFMD-CP`, sur `a3-temporal-plausibility`, avec Docker et le conteneur isolé A3 déjà présents :

```powershell
.\scripts\cpm\run-calibration-validation.ps1

# Variante dans un nouveau dossier explicitement nommé :
.\scripts\cpm\run-calibration-validation.ps1 -Case calibration-reproduction-001
```

Le script refuse un dossier existant, préserve les preuves antérieures, reproduit les jointures et le tracker, utilise d'abord le binaire A3 archivé pour la référence, compile seulement les unités F2MD modifiées, exécute unités/corpus/sweeps, puis les deux passages natifs et leurs comparaisons. Il s'arrête au premier échec et rétablit l'état arrêté du conteneur s'il l'a démarré. Les étapes ont été réellement exécutées séparément ; le wrapper complet a été vérifié syntaxiquement, sans refaire inutilement les deux simulations.

Les changements d'outillage sont `calibration_*.py`, `run-calibration-validation.ps1`, le test C++ supplémentaire, l'option de tests du builder et la lecture d'une politique temporelle dédiée dans `a3_native.py`. Cette dernière n'autorise que quatre paramètres temporels, aucun seuil de vitesse A2. [Sources et empreintes](calibration-20261108-190113/calibration-source-hashes.json), [sources F2MD exécutées](calibration-20261108-190113/source-hashes.json).

**1736 fichiers antérieurs vérifiés inchangés**, y compris les preuves et le rapport A3 initial. [Préservation](calibration-20261108-190113/preservation-after.json). Image Artery originale et ses bibliothèques conservées ; aucune image reconstruite. Calcul dans `exfmd-cpm-a3`, réseau isolé, 2 CPU et 4 Gio maximum ; conteneur arrêté après les tests. CARLA/ROS et les autres conteneurs ExFMD n'ont pas été démarrés ; les conteneurs des autres projets restent dans leur état initial. Aucun AddObj/DropObj, aucun autre scénario d'attaque, aucun commit ni push.

La politique retenue reste **provisoire**. L'étude porte sur une courte séquence, deux pistes de véhicules et des mesures corrélées. La mémoire des observations est bornée, sans benchmark sous forte charge. La calibration physique des centroïdes, les covariances de vitesse, les écarts de géoréférence, les autres classes et les changements de trajectoire nécessitent des données supplémentaires et une référence indépendante. Les décisions restent partielles (`complete=false`) ; ni les répétitions ni les contrôles désactivés ne deviennent des preuves de message sain.

La prochaine étape utile est de qualifier le contrat d'estimation — point suivi, transitoire d'initialisation, visibilité et incertitude — avant de justifier des marges directionnelles ou spatiales supplémentaires. La présente étape ne valide ni FPR/TPR, ni précision de détection, ni réactivation de Kalman/FoV.
