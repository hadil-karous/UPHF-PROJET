# A3.3 — Qualification des estimations FusionDetector

8 novembre 2026 — branche `a3-temporal-plausibility`. Modifications locales, sans commit ni push.

## Résultat

**Les 24 dépassements restants sont reliés à leurs états, mesures et historiques. Des indicateurs explicites de qualité d'estimation ont été ajoutés à FusionDetector et au JSON de perception, sans changer les seuils ou les décisions F2MD.**

Le replay des **74 trames / 148 états** donne les mêmes positions, vitesses et covariances avant/après. Les **38 CPM reconstruits sont identiques aux captures, octet pour octet**. Le passage Artery/SUMO retenu reçoit et contrôle **76 messages** et retrouve exactement les **24 occurrences**, avec les mêmes 76 décisions que la calibration précédente.

Un défaut distinct a été corrigé : les trames entièrement vides n'incrémentaient pas les mesures manquées, empêchant l'expiration des pistes. Il n'apparaît pas dans ce corpus et ne sert donc pas d'explication aux 24 occurrences.

Preuves : [qualification-20261108-192445](qualification-20261108-192445/), [synthèse finale](qualification-20261108-192445/summary.json).

## 1. Les 24 occurrences et leurs causes

Le [JSON exhaustif](qualification-20261108-192445/analysis-validated/exceedances-24.json) contient chaque résultat, son SHA-256, les trames courante et antérieure acceptée, les états monde, l'acteur CARLA, les détections disponibles, les covariances du modèle, les innovations/corrections, les références simulées et les fichiers sources. Le [CSV](qualification-20261108-192445/analysis-validated/exceedances-24.csv) permet de comparer directement ces valeurs.

Station source **88**, récepteurs **158 et 229**, pistes **0 → acteur CARLA 14**, **1 → acteur 15**. Les 24 occurrences représentent **12 comparaisons source de contrôle**, sur **9 états source distincts** ; les deux récepteurs observent les mêmes paquets. Les correspondances SUMO `14 → hero1`, `15 → hero2` restent des inférences géométriques étayées à l'étape précédente, pas un dictionnaire d'identités directement archivé.

| Contrôle | Trames / piste | Antécédent accepté | Situation à la trame signalée | Occurrences |
|---|---|---|---|---:|
| Direction | 1161, 1163, 1165 / 0 | 1159 | Mise à jour par mesure ; âges de piste 0,4 / 0,5 / 0,6 s ; 9 / 11 / 13 mesures cumulées | 6 |
| Direction | 1183, 1185, 1187 / 1 | 1181 | Prédiction ; dernière mesure à 50 ms ; âges de piste 1,5 / 1,6 / 1,7 s | 6 |
| Vitesse | 1211, 1213, 1215 / 1 | 1209 | Prédiction ; dernière mesure à 50 ms ; âges de piste 2,9 / 3,0 / 3,1 s | 6 |
| Position/vitesse | 1211, 1213, 1215 / 1 | 1209 | Les mêmes états que la ligne précédente | 6 |

### Direction de la piste 0 : transitoire et corrections de mesure

Les trois résultats sont produits après une mise à jour, pas pendant une absence de mesure. Le tracker a démarré avec une vitesse nulle et une grande covariance ; la première vitesse publiée était inconnue, puis les composantes sont estimées depuis les positions des centroïdes.

Les innovations et corrections reproduisent exactement les états archivés. Dans les intervalles comparés, la correction horizontale la plus importante se situe à la trame **1160**. Les directions de vitesse suivies évoluent pendant ces corrections, tandis que la référence simulée de cette famille indique un mouvement presque rectiligne : variations inférieures à environ **0,011°**, selon l'analyse de calibration.

**Établi :** contribution numérique des mises à jour à l'évolution des composantes et de l'angle ; phase précoce de l'estimation ; divergence avec la référence interne d'origine du véhicule. **Non établi :** part physique exacte de visibilité/occlusion et erreur réelle du point suivi. Le centroïde visible n'est pas l'origine du véhicule ; l'écart ne suffit pas à conclure à une attaque ou à un faux positif physique.

### Direction de la piste 1 : mises à jour intermédiaires puis prédiction

Les trames signalées sont prédites et n'ont pas de correction courante. Elles suivent cependant des mesures intermédiaires : la correction maximale dans ces intervalles est celle de **1182**. Les états prédits propagent ensuite les vitesses corrigées. Le temps depuis la dernière mesure vaut seulement **0,050000000745 s** ; il ne s'agit pas d'une piste sans observation depuis 1,5 seconde.

**Établi :** la prédiction seule conserve VX/VY dans ce modèle ; les changements proviennent des mises à jour précédentes. L'historique F2MD reste volontairement celui de 1181 après rejet, donnant des comparaisons de 0,1 / 0,2 / 0,3 s. **Non établi :** une borne physique d'erreur angulaire permettant de transformer ces résultats en succès de contrôle. Le nombre de mesures ou une courte absence ne fournit pas cette borne.

### Vitesse et position/vitesse : correction à la trame 1210

Les six comparaisons source concernent trois états prédits après des mises à jour. La correction dominante est retrouvée à **1210**, entre l'antécédent F2MD accepté **1209** et les états signalés. Sa correction horizontale atteint **0,653 m**. Les prédictions de 1211/1213/1215 propagent des états déjà corrigés ; elles ne créent pas seules ce saut.

À **1211**, la variation de vitesse décodée est **0,543628 m/s en 0,1 s**, pour une borne de **0,314142 m/s**. Le déplacement vaut **0,862529 m**, pour une borne de **0,591299 m**. Les références SUMO et les positions d'origine sauvegardées diffèrent des états de centroïdes suivis ; elles sont enregistrées dans le JSON joint, avec les états antérieurs.

**Établi :** la correction de filtre contribue directement à l'incohérence entre positions/vitesses successives, et les mesures brutes du centroïde changent par rapport à la pose simulée. **Non établi :** le mécanisme optique précis et une incertitude calibrée couvrant cette correction. Les nuages complets par trame ne sont pas disponibles. Ces résultats restent signalés.

### Portée des références

Les poses et vitesses proviennent de `attempt-02/positions.csv`, les états et centroïdes des fichiers `fusion/frame-*.json`. Ce sont des références internes au simulateur. La position de l'origine d'un acteur et celle d'un centroïde de points visibles représentent des points différents ; une comparaison directe de leurs erreurs contient ce biais de définition. Aucune précision physique indépendante ni aucun FPR/TPR ne sont calculés.

## 2. Ce que les covariances et innovations permettent de dire

Le modèle existant est conservé : état `[x,y,z,vx,vy,vz]` en coordonnées monde CARLA, observation des trois positions, matrice de transition utilisant le temps écoulé, **P initiale = 10 I**, **Q = 0,1 I par prédiction**, **R = 0,5 I**. Les entrées de covariance de position et de vitesse ont les unités de leurs composantes respectives. Q n'est pas remplacée ici par un modèle continu discrétisé en fonction de `dt`.

Les **73 intervalles capteur** valent environ 50 ms. Le CPM échantillonne ce suivi autour de 100 ms ; une correction de mesure peut donc intervenir entre deux CPM. Aucun défaut de conversion temporelle ou de repère supplémentaire n'est confirmé.

Les nouvelles traces exposent :

```text
innovation y = z − H x_prédit
S = H P_prédit Hᵀ + R
NIS_modèle = yᵀ S⁻¹ y
correction = x_corrigé − x_prédit
```

Ces calculs sont descriptifs et ne changent ni le gain, ni l'état, ni P. La mise à jour de covariance originale est conservée. Les valeurs propres symétrisées observées restent positives, avec un minimum d'environ **0,179** : aucune instabilité numérique de P n'est démontrée sur ces données et aucune réécriture de covariance n'a été entreprise.

Sur les **124 mises à jour**, les NIS du modèle vont de **0,00461 à 1,65706**. L'indicateur `sqrt(P_vxvx + P_vyvy)` varie d'environ **2,108 à 4,489 m/s** sur les 148 états. Il décrit le modèle ; ce n'est ni un intervalle de confiance physique, ni une probabilité de précision. Le caractère isotrope de Q/R, le biais de centroïde et les corrélations entre observations ne sont pas calibrés.

Exemple révélateur : les états prédits 1211, 1213, 1215 ont pour dernière mise à jour des NIS respectifs d'environ **1,606**, **0,539**, **0,0388**. Leurs dépassements F2MD persistent. Une petite innovation relative à ce modèle ne prouve donc pas que la vitesse ou la direction est physiquement précise.

Ni un nombre élevé de mesures, ni la disparition d'une alerte, ni un NIS faible ne suffit à définir une estimation fiable. Le `score=1.0` historique est une valeur constante, **pas une probabilité de fiabilité**.

## 3. Mécanisme de qualification effectivement ajouté

Le nouveau module [estimation_quality.py](../../cosimulation/carla_multi_agent/estimation_quality.py) produit un bloc facultatif **`estimation_quality`**. [FusionDetector](../../cosimulation/carla_multi_agent/fusion_detector.py) le fournit avec chaque état ; [perception_contract.py](../../cosimulation/carla_multi_agent/perception_contract.py) le conserve dans le JSON de perception par copie indépendante.

| Information | Sens exact |
|---|---|
| `phase=initializing` | Première observation ; aucune vitesse précédemment estimée |
| `phase=measurement_updated` | Une mesure a corrigé cet état |
| `phase=prediction_only` | Pas de correction de mesure pour cet état |
| `qualification=insufficient_observation` | Initialisation ou absence de mesure courante ; **pas une conclusion de normalité** |
| `qualification=uncalibrated_estimate` | État mis à jour, mais précision physique non qualifiée |
| `qualification=technical_error` | État/covariance non fini ou covariance numériquement invalide |
| Âge de piste / âge dernière mesure / hits / misses / mises à jour consécutives | Indicateurs d'observabilité, sans seuil arbitraire « fiable après N mesures » |
| `current_update` | Innovation et correction **courantes**, `null` en prédiction |
| `last_update` | Dernière correction connue, distinguée de la correction courante et accompagnée de son âge |
| Diagonales P/Q/R, NIS, cadre monde | Diagnostic explicite du modèle, `physically_calibrated=false` |

Sur le corpus : **2 initialisations, 124 états mis à jour, 22 prédictions**. La qualification indique 24 états à observation insuffisante et 124 estimations non calibrées. Ces **24 états** ne sont pas les **24 occurrences F2MD** : les unités de comptage et les objets concernés sont différents. Parmi les occurrences F2MD, **18** concernent des états prédits et **6** des états mis à jour.

**Limite de transport importante :** ce mécanisme est local au producteur et à son JSON de perception. Il n'est pas un nouveau champ ETSI. Aucune covariance monde n'est convertie en confiance ASN.1 ENU et aucune valeur n'est inventée dans les CPM. Le constructeur R2 ignore ce bloc facultatif ; les récepteurs F2MD des paquets rejoués ne le reçoivent donc pas. Aucun filtrage F2MD par qualité n'est activé. Les 24 dépassements restent présents et les verdicts restent partiels.

Le test de jointure par trame vérifie que le bloc est conservé et que les horloges CARLA/SUMO restent distinctes. Il ne constitue pas un test de middleware ROS vivant.

## 4. Correction ciblée des états prédits

Le chemin sans aucune détection de `FusionDetector._update_trackers` prédisait les pistes, mais n'incrémentait pas `misses`. Une piste pouvait donc survivre indéfiniment malgré `max_misses=3`.

La correction incrémente le compteur aussi lors d'une trame entièrement vide, en conservant la politique d'expiration existante. Aucun seuil F2MD, poids de filtre ou délai d'expiration n'a été augmenté.

| Six trames vides synthétiques après initialisation | Avant | Après |
|---|---|---|
| Compteur de mesures manquées | 0, 0, 0, 0, 0, 0 | 1, 2, 3, puis piste supprimée |
| Survie après quatre trames vides | Oui | Non |

[Contre-exemple avant/après](qualification-20261108-192445/analysis-validated/dropout-counterexample.json). La réacquisition avant expiration conserve l'ID et remet l'âge de dernière mesure à zéro ; elle est testée. Ce défaut n'est pas observé dans les 74 trames archivées, qui contiennent toujours une détection d'au moins un acteur. Il ne doit pas être utilisé pour justifier une réduction fictive des dépassements.

## 5. Comparaison avant/après et tests

| Mesure | Avant A3.3 | Après A3.3 |
|---|---:|---:|
| États suivis comparés | 148 | 148 |
| Écart maximal positions/vitesses, replay avant/après et archive | — | **0** |
| Écart maximal de covariance, avant/après | — | **0** |
| Contrats physiques avant/après, même calcul géographique | Référence | **74 identiques** après retrait du seul bloc ajouté |
| Indicateurs explicites de qualité | Absents | Présents sur 148 états |
| Charges UPER identiques aux captures | Référence | **38/38**, encodées puis décodées avec Vanetza |
| Direction / vitesse / position-vitesse F2MD | 12 / 6 / 6 | **12 / 6 / 6** |
| Politique temporelle | 3 / 4,5 m/s² ; 90°/s ; tolérance 3 m/s | **Inchangée** |

Le recalcul géographique depuis les points archivés est effectué sans nouvelle carte CARLA. Les différences avec les nombres archivés sont au plus **7,2 × 10⁻¹⁰ m** pour les positions, **7,2 × 10⁻¹⁰ m/s** pour les vitesses et **1,8 × 10⁻⁸ degré** pour l'orientation. Les calculs avant/après sous le même environnement sont identiques ; le contrôle décisif sur les charges quantifiées reste l'égalité exacte des 38 UPER. [Détail numérique](qualification-20261108-192445/geographic-recompute-errors.json).

### Tests réussis

- **21 tests Python**, dont les 11 régressions A1 antérieures : mesures/temps, modèle Kalman inchangé, états initiaux/prédits/corrigés, innovations et corrections effectives, trames vides, expiration/réacquisition, absence de confidence physique inventée, isolation des copies et jointure du JSON. Une covariance non finie est qualifiée d'erreur technique, jamais normale. [Résultat](qualification-20261108-192445/python-tests-02/python-tests.json), [journal](qualification-20261108-192445/python-tests-02/python-tests.log).
- **26 assertions A2, 103 A3, 132 de calibration**, réexécutées sur les exécutables et la bibliothèque F2MD validés. Les cas synthétiques d'accélération/décélération, de virage de 90° en 100 ms et de saut de 20 m restent détectés. Une forte correction est également visible dans les tests Python sans lissage ni verdict normal ajouté.
- **38 tests de reconstruction/roundtrip UPER** à partir des perceptions enrichies ; seuls l'utilitaire de test C++ et ses liens vers Vanetza sont compilés. **Aucun composant F2MD n'est recompilé**, son code et son empreinte restent inchangés : `1d18655c07c943b0514d2453d139eb1b004329edcefe09a3bd05193d5557e229`. [Résumé C++ et commande](qualification-20261108-192445/cpp-tests-20261108-183416-033249/summary.json), [38 comparaisons](qualification-20261108-192445/cpp-tests-20261108-183416-033249/roundtrips.json).
- Replay ordonné par le vrai `CpmChecks` : **76 décisions identiques** au passage de calibration et **24 occurrences**. [Résultat hors simulation](qualification-20261108-192445/recorded/summary.json).

### Replay Artery/SUMO réussi

Le passage retenu dure **4,5 s simulées**, **3,41 s murales**. Un émetteur rejoue les mêmes 38 CPM ; deux récepteurs chargent le F2MD calibré original, sans attaque. **38 émissions, 76 réceptions/décodages/contrôles**, zéro erreur technique et zéro conversion rejetée. Les **76 décisions** sont identiques au précédent passage retenu, avec **152 observations objet/trame/historique vérifiées**. Les 36 évaluations de vitesse des 20 réceptions natives A2 de référence concordent encore ; le seuil A2 reste à **4,1 m/s** dans ce scénario.

[Exécution](qualification-20261108-192445/native-20261108-183723-349371/result.json), [vérification](qualification-20261108-192445/native-20261108-183723-349371/verification.json), [mémoire du processus](qualification-20261108-192445/native-20261108-183723-349371/memory-maps.txt). Il s'agit d'un replay radio des charges réelles archivées, pas d'une nouvelle chaîne de capteurs CARLA/ROS.

### Échecs et contrôles non exécutés

Les premiers essais d'outillage ont rencontré trois problèmes, corrigés sans changer le modèle physique : comparaison flottante trop stricte avec les nombres géographiques archivés, sérialisation d'un scalaire NumPy, puis chemins Windows utilisés dans le conteneur Linux. Pour ce dernier, le fichier UPER attendu n'était pas ouvert : la comparaison portait sur un tampon vide, pas sur un paquet réellement différent. Les chemins sont normalisés et l'ouverture est désormais vérifiée explicitement. Les journaux/partiels des essais restent conservés ; les résultats retenus sont `analysis-validated` et le dernier dossier C++ indiqué ci-dessus.

Le premier replay natif a dépassé le délai mural de 60 s pendant l'initialisation, à **t=0**, sans émission ni véhicule inséré. Le nettoyage initial n'a pas terminé dans ses 10 s supplémentaires. Le lanceur a été rendu robuste pour journaliser les expirations et terminer uniquement son propre processus ; le second essai autorise 120 s murales, sans changer les 4,5 s simulées. Il a terminé en 3,41 s. **La cause précise du retard initial n'est pas établie** ; aucun contrôle F2MD n'avait encore été exécuté. [Journal de cet essai non retenu](qualification-20261108-192445/native-20261108-183512-873613/artery.log).

CARLA, ROS et les capteurs vivants n'ont pas été relancés. La publication effective des nouveaux diagnostics par ROS vivant, leur réception coopérative et toute calibration contre une vérité terrain indépendante restent **non exécutées**. Aucune nouvelle précision de détection n'est revendiquée.

## 6. Recommandation pour la suite

**Priorité : améliorer et qualifier davantage le suivi et son contrat d'estimation.** La définition du point suivi, les transitoires et les corrections dues aux centroïdes dominent les cas restants. Le simple fait d'exposer P/NIS ne fournit pas une incertitude physique.

La prochaine étape doit fixer un point représentatif stable, conserver la provenance des observations et absences, puis confronter les résidus à une référence distincte et adaptée à ce point. Il faudra tester les biais de centroïdes, la visibilité et les paramètres de bruit, avec des trajectoires distinctes et des intervalles variables, avant de choisir un modèle Q(dt) ou des confiances physiques. Une future règle d'évaluabilité devra conserver **deux axes séparés** : qualité/observabilité de l'estimation et résultat de cohérence. Elle ne devra jamais convertir automatiquement une absence ou une prédiction en succès de détection.

**Ne pas réactiver Kalman F2MD maintenant :** les covariances ne sont pas calibrées, leur repère monde n'est pas le contrat de confiance ENU du CPM, et le point suivi reste un centroïde visible. **Distance/FoV reste également prématurée** faute de couverture/IDs capteurs et de géométrie d'objet suffisamment qualifiés dans les messages. Ces travaux pourront être séparés ensuite ; ils ne doivent pas servir à masquer l'incertitude actuelle.

## 7. Reproduction et préservation

Depuis `D:\ExFMD-CP`, branche A3, Docker et conteneur isolé `exfmd-cpm-a3` disponibles :

```powershell
.\scripts\cpm\run-qualification-validation.ps1

# Nouveau dossier nommé explicitement :
.\scripts\cpm\run-qualification-validation.ps1 -Case qualification-reproduction-001
```

Le script utilise les sources A1 archivées comme référence avant A3.3, refuse d'écraser un dossier, exécute les tests Python, le replay pairé, les tests C++ conservés, l'utilitaire ASN.1 et un seul replay natif. Il réutilise la bibliothèque calibrée en lecture seule et rétablit l'état arrêté du conteneur s'il l'a démarré. Les étapes du passage présenté ont été exécutées séparément ; le wrapper a été vérifié syntaxiquement, sans refaire inutilement la suite complète.

Modifications fonctionnelles : `fusion_detector.py`, nouveau `estimation_quality.py`, ajout facultatif du bloc dans `perception_contract.py`. Modifications d'outillage : tests Python, utilitaire de roundtrip, scripts `qualification_*`, sélection explicite d'une bibliothèque de replay existante et supervision du délai dans `a3_native.py`/`a3_verify_native.py`. [Sources archivées et empreintes](qualification-20261108-192445/source-hashes.json).

Les **2032 fichiers antérieurs vérifiés sont inchangés** et les images originales sont préservées. [Contrôle des fichiers](qualification-20261108-192445/preservation-after.json). Les autres conteneurs restent dans leur état initial ; le conteneur de test est arrêté après le passage. Aucun scénario d'attaque, aucun AddObj/DropObj, aucune reconstruction d'image, aucun commit ni push.
