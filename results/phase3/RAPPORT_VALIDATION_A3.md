# A3 — Correction et validation des contrôles temporels F2MD

8 novembre 2026 — branche `a3-temporal-plausibility`, base `4e66cb10cf0363ad1737eea992ecdfc89230c43b`. Aucun commit ni push effectué pour A3.

## Résultat et portée

**A3 est implémentée et validée fonctionnellement dans le véritable F2MD pour le contrat R2 testé.** Les historiques utilisent les dates complètes et les IDs R2, et les contrôles temporels sont effectivement exécutés dans le scénario Artery/SUMO. **103 assertions C++ A3, 26 assertions A2, 38 CPM A1 rejoués hors simulation et 76 réceptions natives réussissent les vérifications.**

Les contrôles signalent aussi **40 dépassements de seuil dans le scénario natif sans attaque**. Ce sont des incohérences selon les règles configurées, pas des attaques confirmées. La calibration physique et la précision de détection restent ouvertes. Aucun contrôle non évaluable n'est utilisé pour déclarer le message sain.

Toutes les nouvelles preuves sont dans [a3-20261108-182931](a3-20261108-182931/). [Synthèse vérifiée](a3-20261108-182931/summary.json).

## 1. État initial et défauts confirmés

La branche initiale était `main` ; `main` et `fix/cpm-f2md-integration` pointaient sur le commit A1/A2 `4e66cb1`. Les sources A1/A2 étaient suivies par Git, leurs rapports et preuves présents sous `results/phase1/`. Les modifications locales de résultats ont été conservées lors de la création de la nouvelle branche. Aucun développement A3 préexistant n'a été utilisé.

Docker **29.2.0**, image locale `sarra13ba/exfmd-artery:1.0`, empreinte `sha256:333eddecf31deda29368a7512074dc959ece026155ced270ebb763c1278fb511`. Le F2MD original de cette image a l'empreinte `b961e773616bed2684fec6a8c6bae0c0788df539b89b3e292bac6eead1616e51`.

Les [constats enregistrés avant correction](a3-20261108-182931/DEFAUTS_AVANT_CORRECTION.md) distinguent le chemin historique défectueux du chemin R2 A2, qui désactivait encore les contrôles temporels :

| Défaut confirmé | Conséquence |
|---|---|
| `long delta_Time = (...) / 1e3` | Le littéral `1e3` est flottant, mais l'affectation au `long` tronque ensuite : 1 ms et 100 ms deviennent 0 s. |
| Différence entre deux `generationDeltaTime` modulo 65536 | Rollover interprété comme un temps négatif ; l'instant complet conservé par A2 n'alimente pas l'ancien historique. |
| Delta propre à chaque objet ignoré dans l'intervalle | Une mesure réémise peut être prise pour une nouvelle observation. |
| VX/VY fournis à une fonction attendant module/direction | Comparaisons de vitesse et d'angle incorrectes ; autre troncature dans `int angleDelta`. |
| Positions entières divisées par 100 et borne en cm/s | Perte des centimètres et comparaison dimensionnellement incorrecte. |
| Historique du dernier CPM par station | Un objet absent de cette dernière liste perd son antécédent utile ; les rejets peuvent remplacer l'historique. |
| Kalman alimenté par les mêmes temps tronqués et contrats incomplets | Ses résultats ne peuvent pas être réactivés avec confiance à cette étape. |
| Paramètres `CPparams` statiques dans le header du service | Plusieurs instances du récepteur peuvent partager la dernière configuration écrite. |

## 2. Code réellement modifié

| Fichier / fonction | Changement |
|---|---|
| [TemporalPlausibility.h](../../artery-services/cpm/TemporalPlausibility.h), `Engine::evaluate` | Nouveau modèle interne R2 et historique par `(récepteur uint64, station uint32, objet uint16)` ; dates `int64_t`, intervalles `double`, contrôles et mise à jour transactionnelle. |
| [R2Temporal.h](../../artery-services/cpm/R2Temporal.h), `prepare` | Extraction typée des champs R2, delta signé et disponibilités ; IDs 0…65535 conservés, ID absent laissé absent. |
| [R2ToLegacy.h](../../artery-services/cpm/R2ToLegacy.h), `Conversion`, `convert` | Date explicitement 64 bits ; mode enveloppe pour A3. Le mapping historique strict d'A2 reste disponible et testé. |
| [F2MD_CPService.cc](../../artery-services/F2MD/F2MD_CPService.cc), `indicate` | Horloge complète fournie par `Timer`, contexte A3, traces de réception/décodage/conversion/contrôle et erreurs techniques. |
| [F2MD_CPService.h](../../artery-services/F2MD/F2MD_CPService.h) | Historique et paramètres propres à chaque instance. |
| [F2MD_CPFacility.cc](../../artery-services/F2MD/F2MD_CPFacility.cc), `onCPM` | Branche R2 A3 vers le véritable `CpmChecks`, avant l'ancien `NodeHistoryCpm` et le classement des nœuds accusés. |
| [CpmChecks.cc](../../artery-services/F2MD/mdFiles/mdChecks/CpmChecks.cc), `CpmChecksum` | Appel du moteur temporel avec les paramètres F2MD réels et le callback original `speedPlausibility(x,y)`. |
| `A3ReplayService.{cc,ned}`, `scripts/cpm/a3_*.py`, `tests/cpm/test_a3.cpp` | Replay des octets originaux avec provenance et calendrier ; compilation isolée, unités, comparaison A2 et vérification native. |

Le header du service et le source de la facility, auparavant absents du dépôt local corrigé, ont été repris des copies auditées de l'image. Leur identité avec les fichiers originaux de l'image a été vérifiée avant compilation. Le code historique restant n'a pas été réécrit : **la correction A3 s'applique au chemin R2 explicite**.

### Contrat temporel et historique

L'instant d'un objet est `referenceTime + measurementDeltaTime`, selon le contrat signé vérifié dans A1 et les bibliothèques de cette image. L'intervalle utilise les **mesures acceptées de cet objet**, jamais la date de réception précédente ni les 16 bits historiques :

```text
dt_s = double(current_measurement_ms - previous_accepted_measurement_ms) / 1000.0
```

L'absence d'objet dans un CPM et le réordonnancement de la liste n'effacent pas sa piste. L'initialisation ne produit aucun succès de cohérence nécessitant deux observations. Une mesure sans vitesse peut initialiser sa date ; la cohérence de vitesse reste non évaluable tant que les deux vitesses nécessaires ne sont pas disponibles.

Mesures répétées, conflictuelles au même instant, régressives, futures et anciennes : **non évaluables**, avec raison explicite et sans remplacement de l'antécédent valide. Une répétition ne prolonge pas la rétention. Une incohérence cinématique est `anomaly` et ne remplace pas non plus la référence valide. Une exception technique annule les changements du message entier, y compris ceux de ses objets déjà parcourus.

Les valeurs de politique restent explicites dans chaque résultat : âge et intervalle maximum **5 s**, rétention **15 s** dans les configurations testées. Un intervalle trop grand réinitialise la comparaison ; les entrées expirées sont purgées à la réception suivante. L'horloge réceptrice régressive, les paramètres invalides et les résultats non finis sont des **erreurs techniques**, pas des anomalies. Une limite de 65536 entrées borne le stockage du moteur.

Pour dépasser les limites R1, A3 fournit à la facility une **enveloppe historique valide sans objets**, accompagnée du modèle interne R2 complet utilisé par ses contrôles. Elle ne fabrique ni ID R1 ni delta tronqué pour les objets. Les IDs absents restent `null`. Les classes et autres champs ASN.1 originaux restent conservés dans les octets R2 journalisés ; l'historique temporel ne remplace pas un stockage complet de toutes ces métadonnées.

### Contrôles et verdicts

- **Vitesse A2 :** même méthode à deux composantes, mêmes unités cm/s, même logique et mêmes valeurs de seuil dans chaque contexte. Une vitesse indisponible n'est jamais remplacée par zéro.
- **Cohérence de vitesse :** différence des normes XY, converties en m/s, comparée à la limite d'accélération/décélération multipliée par `dt_s`. Marge de quantification de deux vecteurs : `2 × sqrt(2) × 0,005 m/s`.
- **Direction :** angles calculés depuis VX/VY, plus court écart angulaire, degrés par seconde et marge de quantification. Direction non évaluable à une vitesse ≤0,2 m/s.
- **Position/vitesse :** déplacement horizontal dans un même plan ENU, après prise en compte du changement d'origine WGS84 de l'émetteur. Borne en mètres : `(max(v_ancien, v_actuel) + tolérance_vitesse) × dt_s + 0,05`. Origine/position manquante ou séparation des origines >500 m : non évaluable. Ce contrôle temporel n'est pas le contrôle de distance/FoV.
- **Distance/FoV et Kalman :** toujours désactivés et explicitement non évaluables. Aucune dimension, accélération, couverture ou incertitude physique n'est inventée.

Chaque contrôle porte `passed`, `anomaly` ou `non_evaluable` ; une exception est journalisée `technical_error`. Le message conserve **`complete=false`** et un verdict `partial`, `anomaly` ou `non_evaluable`. `passed` concerne un contrôle précis, jamais un verdict global de message sain. Les anciens writers « Genuine » et d'alertes ne sont pas utilisés pour déduire un verdict global de ces états partiels.

## 3. Tests C++ et comparaison avant/après

Les [103 assertions A3](a3-20261108-182931/build/test_a3.json) utilisent le F2MD recompilé et les véritables encodeurs/décodeurs Vanetza. Elles couvrent les intervalles de 1/100 ms, rollover, stations multiples dont `4294967295`, deux récepteurs, IDs 256/65535, listes réordonnées, objet absent de la dernière liste, répétitions/conflits/régression/futur, absence de vitesse/ID/origine/historique, expiration et reprise après rejet, composantes négatives et latérales, angles, accélération/décélération et unités.

Les cas de régression d'horloge et de paramètres invalides passent par `CpmChecks`. Les injections d'exception et de NaN ciblent directement le moteur pour vérifier le rollback, notamment après traitement du premier objet d'un message. Ces injections unitaires ne sont pas présentées comme des erreurs observées sur la radio. Un paquet tronqué échoue avec le vrai décodeur.

| Exemple compilé / encodé-décodé | Avant | A3 |
|---|---:|---:|
| Intervalle 1 ms | 0 s | **0,001 s** |
| Intervalle 100 ms | 0 s | **0,1 s** |
| Modulo 65530 → 94, soit +100 ms réel | −65 s après troncature | **+0,1 s** |
| ID R2 65535 | Refus du mapping R1 strict | **Historique avec ID 65535 exact** |
| Mesure répétée | Pas de garde dédiée dans l'ancien historique | **Non évaluable, pas de mise à jour** |
| Erreur de contrôle | Absence de résultat potentiellement confondue avec zéro | **Exception technique, rollback** |

Les [26 assertions A2](a3-20261108-182931/build/test_a2.json) passent également. La suite reprend la conversion historique stricte et le contrôle original de vitesse ; elle ne prétend pas que les nouvelles données A3 sont rétrécies au format R1.

## 4. Replay hors simulation avec provenance A1

Les **38 charges R2 du passage A1 `attempt-02`** ont été rejouées dans l'ordre de leur référence temporelle, avec SHA-256 exact, trame CARLA, IDs, temps CARLA/SUMO et émission issus du CSV de validation A1. La réception hors simulation est placée à la référence d'émission du message ; aucun temps mural de 2026 n'est comparé à l'époque du scénario de 2018.

Résultat : **76 observations d'objets**, zéro erreur technique ; 2 initialisations, 63 mises à jour et 11 rejets, dont 2 répétitions. Intervalles effectivement utilisés : **0,1 à 0,4 s**. Dépassements : **3** de vitesse, **6** de direction et **2** de position/vitesse. Ici « vitesse » désigne sa cohérence temporelle ; la plausibilité de vitesse A2 ne signale aucune anomalie.

La régression compare en plus les **76 CPM A2** (38 anciens et 38 A1) : résultats de contrôle A2 identiques pour les 76 messages, dont **150 évaluations de vitesse**. Dans le nouveau chemin temporel A3, les **74 vitesses disponibles du corpus A1** ont exactement les mêmes résultats que dans A2.

Preuves : [résumé du dernier replay](a3-20261108-182931/recorded-20261108-174159-341503/summary.json), [contrôles détaillés](a3-20261108-182931/recorded-20261108-174159-341503/a3-controls.json), [provenance et paquets](a3-20261108-182931/recorded-20261108-174159-341503/replay-index.json), [régression A2](a3-20261108-182931/recorded-20261108-174159-341503/a2-regression.json).

## 5. Véritable scénario Artery/SUMO

Scénario dédié : **4,5 s simulées**, **14,56 s murales**, trois véhicules SUMO, un émetteur de replay et deux récepteurs F2MD (**158 et 229**). Station source des messages : **88**. Les octets R2, leurs dates et leur ordre sont conservés. Aucun nouveau passage CARLA/ROS n'a été lancé.

**38 CPM émis, 76 reçus, décodés et préparés ; 76 appels de `F2MD_CPFacility::onCPM` et 76 appels des contrôles temporels observés.** Zéro erreur technique et zéro conversion rejetée. Les 76 résultats natifs sont identiques au recalcul par le véritable `CpmChecks` avec les horloges et paramètres effectivement observés. Une vérification indépendante relie les **152 observations** aux trames source et aux dates du dernier état accepté, y compris après rejet.

| Contrôle natif | `passed` | `anomaly` | `non_evaluable` |
|---|---:|---:|---:|
| Plausibilité de vitesse A2 | 148 | 0 | 4 |
| Ordre / fraîcheur temporelle | 150 | 0 | 2 |
| Cohérence de vitesse | 120 | 22 | 10 |
| Cohérence de direction | 130 | 12 | 10 |
| Cohérence position/vitesse | 136 | 6 | 10 |
| Distance/FoV, par message | 0 | 0 | 76 |
| Kalman, par message | 0 | 0 | 76 |

Les quatre contrôles temporels représentent **608 résultats**, dont **576 évaluables** : 536 succès de contrôle et 40 dépassements ; 32 non évaluables. L'historique présente **4 initialisations, 112 mises à jour, 36 rejets**. Les 40 dépassements sont des occurrences de contrôles, pas 40 messages ni 40 objets distincts.

Les motifs non évaluables sont l'initialisation, la vitesse absente au premier point ou au point précédent, et les mesures répétées. Les répétitions sont comptées relativement à l'état **accepté** : une mesure déjà rejetée pour incohérence physique n'est pas considérée comme une nouvelle référence historique lors de sa réémission. Les cas futurs/régressifs/expirés sont couverts par les unités ; ils n'ont pas été observés dans ce scénario court.

La cartographie mémoire confirme le chargement de la bibliothèque A3 et du core A1 corrigé, et l'absence du module F2MD original homonyme. F2MD A3 : `c37605c1ee1e9e13c78309d0147b6e888492aacc44aee30ca051e9c9721dfe2b`. Les dépendances réelles comprennent Vanetza ASN.1 R2/R1/support, Artery envmod/core, TraCI, INET et OMNeT++ ; aucun de ces composants n'a été reconstruit, hors les unités F2MD modifiées et le service de replay.

**Précision importante sur les seuils A2 :** hors simulation, le harness A2 utilise 70 m/s. Dans le scénario natif, la facility historique initialise déjà le seuil à `SUMO maxSpeed + 0,1`, donc **4,1 m/s** ici. A3 conserve ce comportement et cette valeur. La facility fournit aussi **1,6 m/s²** d'accélération et **4,6 m/s²** de décélération, contre 3/4,5 dans le harness hors simulation. Cela explique une partie des différences de rejets entre les deux contextes ; les résultats natifs recalculés avec leurs paramètres concordent intégralement. Les **36 évaluations de vitesse des 20 réceptions natives A2 antérieures** ont également été retrouvées identiques dans A3 pour les mêmes charges.

Preuves : [résultat natif](a3-20261108-182931/native-20261108-174221-383958/result.json), [vérifications](a3-20261108-182931/native-20261108-174221-383958/verification.json), [comparaisons des historiques](a3-20261108-182931/native-20261108-174221-383958/history-comparisons.json), [anomalies chiffrées](a3-20261108-182931/native-20261108-174221-383958/anomalies.json), [journaux structurés](a3-20261108-182931/native-20261108-174221-383958/events/), [mémoire du processus](a3-20261108-182931/native-20261108-174221-383958/memory-maps.txt), [dépendances](a3-20261108-182931/build/ldd.txt).

### Exemples réellement comparés

- Récepteur **158**, trame **1157**, objet **1** : vitesse **0,580517 → 0,882950 m/s** en **0,1 s** ; variation **0,302433 m/s**, borne **0,174142 m/s**. `speed_consistency=anomaly` ; la référence reste la mesure précédente.
- Trame suivante **1159**, même objet/récepteur : comparaison à **448538400200 ms**, et non à la mesure rejetée de **448538400300 ms** ; mesure courante **448538400400 ms**, donc **dt=0,2 s**. L'état est mis à jour : le rejet n'a pas corrompu l'historique.
- Trame **1211**, objet **1** : déplacement horizontal **0,862529 m**, borne **0,591299 m** pour **0,1 s** ; contrôle position/vitesse en anomalie. Les mètres ne sont plus comparés à une borne laissée en centimètres.

Le corpus vient de centroïdes LiDAR suivis, avec prédictions et incertitudes non calibrées. Ces dépassements peuvent concerner la perception et les limites de politique ; leur cause physique précise n'est pas établie ici. Ils ne justifient aucun classement automatique d'attaquant.

## 6. Erreurs de validation et limites restantes

Un premier lancement du comparateur a sélectionné un fichier `native-attempt-01.log` au lieu du répertoire natif. Le filtrage des répertoires a été corrigé ; seul le comparateur a été relancé. La simulation n'a pas été répétée. Le journal initial reste conservé. Les contrôles finaux passent ; aucun échec technique F2MD n'a été observé dans le passage radio.

La validation acquise concerne le stockage, l'ordre temporel, les unités et l'exécution des contrôles selon les règles explicites testées. Les limites suivantes restent ouvertes :

1. **Calibration du détecteur** : les marges ajoutées représentent la quantification, pas l'incertitude réelle des capteurs. Les seuils cinématiques sont ceux de la politique F2MD et peuvent être hérités du véhicule récepteur. Des incohérences sont signalées sans attaque ; aucun FPR/TPR, taux de détection ou caractère malveillant n'est démontré.
2. **Position horizontale** : calcul WGS84 sur l'ellipsoïde et plan ENU, sans altitude physique inventée ; validation bornée à des origines séparées de moins de 500 m. Terrain incliné, altitude et incertitudes ne sont pas validés.
3. **Radio ciblée** : une station source, deux objets véhicules, deux récepteurs. Les IDs 16 bits élevés, stations multiples, 1 ms, rollover, expiration et erreurs techniques sont testés en C++ avec ASN.1 réel, pas tous sur ce passage radio. Un changement de station/pseudonyme démarre une autre clé ; aucune liaison d'identités n'est inventée.
4. **Horloges** : même époque du scénario Artery ; dérive, désynchronisation entre équipements et politique de tolérance d'horloge restent à qualifier. Les futurs sont non évaluables, pas automatiquement malveillants.
5. **Intégration générale** : A3 est activée par `EXFMD_A3_TEMPORAL=1` dans la configuration dédiée. Le mode A2 reste disponible sans ce contexte. Le chemin R1 historique, les Kalman, distance/FoV, la publication des décisions vers ROS et une nouvelle chaîne CARLA/ROS vivante ne sont pas validés par ce travail.
6. **Charge** : historique borné, mais pas de benchmark sous forte charge. Le moteur conserve le dernier état accepté par piste ; les traces détaillées sont dans les preuves, pas une série complète en mémoire.

Prochaines étapes : confronter ces dépassements aux données de perception et à une vérité terrain, qualifier les incertitudes et la politique de seuils, puis traiter séparément couverture/FoV et Kalman. Ne pas les réactiver uniquement parce que les dates sont maintenant correctes.

## 7. Construction, reproduction et préservation

Compilation dans **`exfmd-cpm-a3`**, nouveau conteneur isolé, réseau `none`, **2 CPU / 4 Gio maximum**, dépôt monté en lecture seule, sorties sous `D:\ExFMD-CP\results\phase3`. Seuls `F2MD_CPService.cc`, `F2MD_CPFacility.cc`, `CpmChecks.cc` et le replay A3 sont compilés ; les autres objets et bibliothèques existants sont réutilisés. Le core A1 validé est chargé explicitement. [Manifeste des sources et commandes](a3-20261108-182931/build/manifest.json), [sources archivées et empreintes](a3-20261108-182931/source-hashes.json).

Depuis `D:\ExFMD-CP`, Docker disponible, sur la branche A3 :

```powershell
# Nouveau dossier horodaté : compilation ciblée, unités A2/A3,
# corpus et provenance, radio native, comparaisons, préservation.
.\scripts\cpm\run-a3-validation.ps1

# Même suite dans un nouveau dossier explicitement nommé.
.\scripts\cpm\run-a3-validation.ps1 -Case a3-reproduction-001
```

Le script refuse un dossier existant et s'arrête au premier échec avant l'étape suivante. Il rétablit l'état arrêté du conteneur s'il l'a démarré. Il ne télécharge ni ne reconstruit d'image. Les étapes ont été effectivement exécutées séparément pour le passage conservé ; le wrapper PowerShell a été vérifié syntaxiquement, sans refaire inutilement toute la simulation.

**Préservation vérifiée : 1402 fichiers antérieurs inchangés**, notamment les preuves A1/A2 et les anciens résultats de détection. [Vérification des fichiers](a3-20261108-182931/preservation-after.json), [conteneurs existants](a3-20261108-182931/container-preservation.json). L'image et le F2MD original sont inchangés. CARLA, ROS et les anciens conteneurs ExFMD sont restés arrêtés ; postgres/pgadmin de l'autre projet sont restés actifs. Le nouveau conteneur A3 est arrêté après les tests.

La configuration fixe la probabilité d'attaque à **0**, le type à Genuine, les mélanges à false, les pseudonymes désactivés et F2MD en réception seule. Deux rôles `Genuine prob=0` sont observés ; ce rôle de scénario n'est pas un verdict de message sain. Aucun AddObj/DropObj ni aucun autre scénario d'attaque n'a été activé. Aucun ancien résultat de détection n'a été modifié, aucun commit ou push effectué.
