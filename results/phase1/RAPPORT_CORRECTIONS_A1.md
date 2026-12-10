# Corrections A1 — CPM Release 2

6 novembre 2026 — branche `fix/cpm-f2md-integration`. Changements locaux, sans commit ni push.

## Résultat

**Le décodage R2 est validé et les corrections du constructeur ont été testées dans le service Artery réellement exécuté.** Les 38 CPM enregistrés sont décodables et valides avec les bibliothèques de l’image ; les 38 échouent avec le décodeur historique. Les corrections passent **34 assertions C++**, **9 tests Python** et une intégration Artery/SUMO de **0,7 seconde**.

La chaîne CARLA → ROS → Artery modifiée n’a pas été relancée avec des capteurs réels. A1 reste donc partiellement validée ; **aucune intégration F2MD, modification de ses contrôles ou activation AddObj/DropObj n’a été entreprise**.

## 1. Décodage du paquet réel

Image utilisée : `sarra13ba/exfmd-artery:1.0`, identifiant inchangé `sha256:333eddecf31deda29368a7512074dc959ece026155ced270ebb763c1278fb511`.

Le programme [decode_cpm.cpp](../../scripts/cpm/decode_cpm.cpp) appelle `uper_decode_complete` et la validation ASN.1 des bibliothèques Vanetza déjà compilées dans cette image. Le paquet [cpm-first-application.uper](cpm-first-application.uper) est consommé intégralement : 94/94 octets, station 88, conteneurs 1 et 5, `referenceTime=448538400234` ms. Cette horloge est celle du scénario configuré en 2018, pas la date du fichier.

| Objet décodé | ID | X / Y / Z, m | VX / VY, m/s | Classe | Champs optionnels |
|---|---:|---|---|---|---|
| 1 | 1 | 5,20 / −0,48 / −1,57 | 0 / 0 | passengerCar | Accélération présente ; dimensions et IDs capteurs absents |
| 2 | 2 | 13,31 / −0,83 / −1,47 | 0 / 0 | passengerCar | Accélération présente ; dimensions et IDs capteurs absents |

Les deux `measurementDeltaTime` valent zéro. Le dump complet montre les accélérations nulles et les confiances indisponibles. Preuves : [JSON R2](decode-before-r2.json), [dump ASN.1 complet](decode-before-full.txt).

La perception originale la plus proche par position contient les pistes **0 et 1**, aux positions `(5,203564 ; −0,485576 ; −1,571057)` et `(13,314392 ; −0,837672 ; −1,473272)` m, vitesses initiales nulles. Les différences sont compatibles avec la troncature centimétrique du constructeur ancien ; les IDs sont réattribués. L’ancien JSONL ne contient pas de trame commune perception/CPM : ce rapprochement par position **ne prouve pas une association temporelle exacte**.

Le décodeur historique retourne **`RC_FAIL`, code 2, zéro octet consommé**, sans exception ni message stderr supplémentaire. Ce sont les erreurs observées, pas une erreur reconstruite par hypothèse. Preuve : [JSON historique](decode-before-legacy.json). L’essai a été étendu aux **38 paquets réels** du 5 novembre : **38 valides R2, 38 échecs historiques** ; décodages, erreurs et comparaisons sont conservés dans [comparison.json](corrections/recorded/comparison.json).

## 2. Code corrigé

| Fichier | Correction |
|---|---|
| `artery-services/cpm/PerceptionCpm.h` | Constructeur R2 commun au service et aux tests ; parseur JSON structuré ; contrat v2 explicite ; IDs de piste conservés ; VX/VY signés ; classes Car/Pedestrian/Cyclist ; unités et bornes vérifiées ; validation ASN.1 avant émission |
| `artery-services/CarlaPerceptionService.{cc,h}` | Source du dépôt mise en cohérence avec le chemin R2 ; utilisation du constructeur testé ; rejet explicite des snapshots invalides/anciens ; réception R2 décodée et validée |
| `cosimulation/carla_multi_agent/fusion_detector.py` | Suivi en coordonnées monde à la pose de mesure LiDAR ; pas temporel mesuré ; snapshot horodaté ; conservation du rendu local pour les consommateurs existants |
| `cosimulation/carla_multi_agent/perception_contract.py` | Conversion géodésique WGS84/ECEF → ENU ; vitesse sol transformée dans le même repère ; jointure par trame CARLA/SUMO ; écriture atomique ; absence de vitesse au premier point |
| `cosimulation/carla_multi_agent/vehicle_agent.py` | Publication du snapshot v2 complet au lieu d’une simple liste sans date |
| `scripts/run_integrated_demo.py` | Enregistrement du temps SUMO par trame ; suppression de l’ajout de la dernière pose ego à une perception d’un autre instant |
| `scripts/run_artery_diagnostic.py`, `scripts/cpm/runtime.py` | Chargement explicite du core corrigé ; vérification de son SHA-256 et des sources ; refus d’utiliser un binaire absent, modifié ou périmé |

### Repères, unités et indisponibilités

Le contrat est désormais `frame=ENU`, `velocity_frame=ground_ENU`, avec date et trame de mesure. Les coordonnées locales sont transformées avec la pose du capteur attachée à la mesure ; le Kalman suit les positions monde. La géoréférence de la carte fournit les conversions vers ENU, sans supposer arbitrairement le signe de l’axe Y. Le premier point d’une piste n’annonce aucune vitesse estimée.

Le repère ENU et les vitesses sol sont requis par les §7.1.8.1/7.1.8.3 ; le §7.1.3 définit une référence véhicule à l’avant et au sol. La référence utilise ici le bas/avant de la boîte connue de l’ego, à la pose de mesure. Source primaire : [ETSI TS 103 324 V2.1.1](https://www.etsi.org/deliver/etsi_ts/103300_103399/103324/02.01.01_60/ts_103324v020101p.pdf).

Positions en mètres → centimètres ; vitesses en m/s → cm/s ; accélérations fournies en m/s² → dixièmes ; dimensions fournies en mètres → décimètres. Les conversions arrondissent et refusent les valeurs physiques qui empiètent sur les codes réservés ; elles ne saturent pas silencieusement. Les IDs 0 à 65535 sont acceptés sans modulo ni réattribution ; doublons et dépassements sont refusés.

`null` ou champ absent reste indisponible. Une vraie vitesse ou accélération nulle fournie reste zéro. Dimensions, accélérations, classification inconnue et informations capteurs ne sont pas inventées. Les classes reconnues sont mappées séparément, dont piéton et cycliste. Les anciennes données sans repère/horloge explicités sont refusées, et ne sont pas réinterprétées en données sol.

La date CARLA est jointe à la date SUMO par **la même trame**, dans les deux ordres d’arrivée possibles. L’original CARLA reste conservé dans le snapshot écrit. Artery calcule un `measurementDeltaTime` signé ; les mesures futures ou trop anciennes sont refusées. Le renommage atomique empêche de lire un JSON partiellement écrit.

## 3. Tests avant/après sur le composant exécuté

La reconstruction compile uniquement `CarlaPerceptionService.cc`, puis réutilise les objets existants pour relier un **nouveau** `libartery_core.so`. Les produits sont sous `D:\ExFMD-CP\results\phase1\corrections`. L’image originale et son core sont inchangés ; commandes, sources et binaires sont identifiés par leurs empreintes dans [component-build.json](corrections/component-build.json).

Les tests unitaires C++ appellent **la même fonction de construction** que le service. Ils encodent, décodent et valident les octets réellement produits. Ils couvrent : stabilité des IDs malgré réordonnancement, bornes 0/65535, vitesse négative et latérale, quantification signée, classes, champs absents/nulls/zéros, âge, horloges, plages, code réservé de vitesse et charges tronquées. Résultat : [34 assertions réussies](corrections/cpp-tests.json).

Les **9 tests Python** exécutent notamment le véritable Kalman et le callback LiDAR, avec API CARLA factice pour les poses/capteurs. Ils vérifient la compensation d’une translation et d’une rotation, le temps variable, la vitesse initiale inconnue, la jointure et l’écriture, ainsi que le refus d’un core périmé. **Ils ne constituent pas un essai de capteurs CARLA ou du middleware ROS.** Preuves : [résultat](corrections/python-tests.json), [journal](corrections/python-tests.log).

Après réussite des tests unitaires, deux configurations natives Artery/SUMO ont utilisé la même fixture, avec classes piéton/cycliste, IDs 71/9 et vitesse signée. Aucun service F2MD n’était chargé. Les paquets ci-dessous ont été capturés après sérialisation, puis décodés avec les bibliothèques réelles :

| Propriété | Core original | Core corrigé |
|---|---|---|
| IDs | 1 et 2 | **71 et 9** |
| VX/VY du premier objet | +5 / 0 m/s | **−3 / +4 m/s** |
| Classes | Deux passengerCar | **Piéton / cycliste** |
| Accélération non fournie | Présente, zéro | **Absente** |
| Mesure antérieure | Delta forcé à zéro | **Delta signé calculé** |
| Réception par le service CPM R2 | Aucun marqueur de réception validée | **Réception R2 validée observée** |
| Paquets capturés sur le slot testé | 5 | 3 |
| Sortie du scénario | 0 | 0 |

Les volumes diffèrent parce que le nouveau service refuse d’émettre avant la date de la fixture ; ils ne mesurent pas un taux de livraison. Preuves avant : [baseline native](corrections/baseline-20261106-145954-894766/result.json). Preuves après, sur le dernier core compilé : [intégration native](corrections/integration-20261106-150133-689442/result.json). Le journal contient `CPM_A1_TX` et `CPM_A1_RX`, propres au nouveau code. Le [dump après correction](corrections/decode-after-full.txt) concerne le roundtrip unitaire ; les JSON des scénarios concernent les émissions natives.

Un premier essai de chargement a échoué sur le symbole `TraCIEnvironmentModelObject`. L’ordre de chargement a été corrigé pour charger envmod et ses dépendances ensemble ; les essais suivants ont réussi. Le journal initial reste conservé dans `corrections/integration-20261106-145446/artery.log`.

## 4. Limites et arrêt avant A2

- **Chaîne complète avec CARLA/ROS vivants non validée.** Les tests couvrent séparément la perception/transport logique et le service natif avec fixture. La prochaine validation A1 doit vérifier leur raccordement vivant et les dates sous charge.
- Le détecteur utilise encore le **centroïde des points visibles**, pas un centre de boîte englobante validé. La projection au sol de la référence ego est une approximation à vérifier sur terrain incliné. Il ne faut pas annoncer une conformité normative complète ou une précision physique validée.
- Les informations de couverture capteur et les incertitudes physiques ne sont pas disponibles dans le contrat actuel ; elles restent absentes/indisponibles. Les dimensions des objets et leurs accélérations ne sont pas déduites arbitrairement.
- Les IDs sont préservés et le dépassement est refusé ; la politique normative de tirage, rétention et renouvellement après pseudonyme n’est pas encore implémentée.
- Le récepteur corrigé constate la réception R2 ; il ne publie pas encore d’objets coopératifs décodés vers ROS. Le bridge RAW continue de transporter les octets.
- Dans l’image inspectée, la recherche des utilisations `r2::Cpm` sous `/artery/src/artery/application` ne retrouve que le constructeur CarlaPerceptionService. Aucun adaptateur réutilisable n’y a été retrouvé. Le point de raccordement futur reste **`F2MD_CPService::indicate`, avant le `CpmObject` historique et l’appel `onCPM`** : décoder/valider R2, convertir explicitement, puis appeler F2MD. Son visiteur historique échoue réellement sur le corpus testé.

Les contrôles F2MD, les paramètres d’attaque codés en dur et les anciens résultats de détection n’ont pas été modifiés. **A2 reste en attente des validations A1 ci-dessus.**

## 5. Reproduction et préservation

Depuis `D:\ExFMD-CP`, Docker démarré et image déjà présente :

```powershell
# Python, décodage réel, corpus réel, C++ et reconstruction du seul composant
.\scripts\cpm\run-tests.ps1

# Même suite, puis baseline et intégration native de 0,7 s, puis synthèse
.\scripts\cpm\run-tests.ps1 -Integration

# Tests Python seuls
C:\Python38\python.exe scripts/cpm/run_python_tests.py
```

Le script réutilise/crée uniquement `exfmd-cpm-a1`, sans réseau externe, dépôt monté en lecture seule, preuves montées sur D:. Il s’arrête au premier échec ; l’intégration ne suit pas un échec unitaire. Les scénarios ont des répertoires uniques. Les commandes ne démarrent pas CARLA/ROS et ne reconstruisent aucune image. Le lancement général du projet exige maintenant le core corrigé avec manifeste à jour ; son fonctionnement complet n’est pas revendiqué ici.

[Synthèse et empreintes](corrections/summary.json). Les trois JSONL intégrés antérieurs sont identiques à leurs SHA-256 relevés dans l’audit A1/A2 ; les captures originales sont conservées. Les conteneurs postgres/pgadmin de l’autre projet sont restés actifs et intacts. Le conteneur de test peut être redémarré par le script de reproduction. Aucun push effectué.
