# Phase 1 — Rapport A1 / A2 : CPM Release 2 et compatibilité F2MD

Date : 6 novembre 2026. Projet : `D:\ExFMD-CP`.

## 1. Conclusion et périmètre

**Le parcours d’émission des CPM Release 2 est identifiable et produit des octets enregistrés. Le raccordement de ces CPM à F2MD n’est pas fonctionnellement démontré.** Deux obstacles distincts sont établis : F2MD n’est pas chargé dans la démonstration intégrée conservée ; lorsqu’il est activé dans le diagnostic historique de compatibilité, son entrée utilise le type CPM historique, sans conversion R2 → historique identifiée dans le chemin inspecté.

Les données arrivent aussi à l’émetteur avec un contrat incomplet. Des informations présentes dans la perception sont perdues : identifiants de suivi, composantes et signes des vitesses, classification détaillée. D’autres manquent dès ROS : dimensions, date de mesure, identité et couverture des capteurs. Un adaptateur de structures seul ne suffirait donc pas à rendre les contrôles F2MD scientifiquement interprétables.

Ce travail se limite à **A1 et A2**. Il reprend [l’audit précédent](../RAPPORT_AUDIT_PEDAGOGIQUE_COMPLET.md), les sources précédemment extraites des images et les résultats existants. Aucun code de production modifié, aucune simulation lancée, aucune image construite, aucune dépendance installée. Les nouveaux fichiers sont uniquement dans `results/phase1/`.

Onze contrôles ciblés hors ligne ont réussi. Leur réussite signifie que les observations et défauts décrits sont reproductibles par ces contrôles ; elle ne signifie pas que le système est conforme ou compatible. **Le décodage ASN.1 complet R2, puis l’essai de décodage historique des mêmes octets, restent « Analyse incomplète ».** Le moteur Docker est arrêté et aucun décodeur ASN.1 approprié n’est disponible dans le Python local examiné. Les en-têtes réseau ont été extraits, sans présenter cette extraction comme un décodage de la charge utile.

### Niveaux de preuve

- **Mesuré ici** : lecture des JSONL, extraction des en-têtes et octets, présence des champs, exécution isolée de deux méthodes Python originales.
- **Établi par les sources** : affectations du constructeur CPM, types ASN.1 utilisés, fonctions et paramètres F2MD.
- **Historique réutilisé** : diagnostics F2MD et inspection de l’image réalisés pendant l’audit précédent.
- **À confirmer** : rejet exact d’une charge utile R2 par le décodeur historique à l’exécution, contenu de chaque objet après décodage ASN.1, attribution de chaque alerte à un contrôle précis.

## 2. Sources déterminantes et provenance

| Élément | Fichier / emplacement | Rôle et portée |
|---|---|---|
| Perception | `cosimulation/carla_multi_agent/fusion_detector.py` | `KalmanTracker.get_state` L58 ; regroupement/filtrage et suivi L159–275 |
| Publication ROS | `cosimulation/carla_multi_agent/vehicle_agent.py` | `_run_detection` L156 ; objets publiés dans un `std_msgs/String` JSON |
| Passage ROS → SHM | `scripts/run_integrated_demo.py` | `Recorder.record`, L45 et suivantes ; écrit `/dev/shm/perceived_0` |
| Émetteur de l’image | `results/audit-support/container-sources/artery/CarlaPerceptionService.cc` | `readCarlaObjects` L122 ; `sendCpm` L181 ; `buildCpm` L218 |
| Source du dépôt | `artery-services/CarlaPerceptionService.cc` | Émetteur historique différent de celui de l’image |
| Capture d’émission | `results/audit-support/container-sources/artery/PacketCaptureRequestInterface.h` | Sérialisation des couches et copie UDP avant transmission à l’interface interne |
| Bridge RAW | `results/audit-support/container-sources/ros/cpm_os_bidge.py` | `_publish_cpm_raw` L57 ; transport d’octets, aucun décodage |
| Récepteur F2MD | `results/audit-support/container-sources/artery/F2MD/F2MD_CPService.cc` | `indicate` L205 ; visiteur historique L208 ; appel `onCPM` L240 |
| Facility F2MD | `results/audit-support/container-sources/artery/F2MD/F2MD_CPFacility.cc` | `onCPM` L182 ; appel des contrôles L191 |
| Contrôles F2MD | `results/audit-support/container-sources/artery/F2MD/mdFiles/mdChecks/CpmChecks.cc` | `CpmChecksum`, distance, cohérences et Kalman |
| Adaptateur annoncé | `results/audit-support/pdf-main/page-041.txt` | Page PDF 41, page imprimée 33, §3.2.6 ; texte extrait du mémoire |
| Image documentée | `results/audit-support/images.txt` | Identités des images utilisées lors de l’audit |

L’image Artery examinée précédemment est `sarra13ba/exfmd-artery:1.0`, identifiant `sha256:333eddecf31deda29368a7512074dc959ece026155ced270ebb763c1278fb511`. L’image ROS est `sarra13ba/exfmd-ros:1.0`. **L’état interne d’un conteneur n’a pas été relu aujourd’hui** : les observations sur son code reposent sur les copies d’audit conservées, et non sur une nouvelle connexion à Docker.

Les empreintes SHA-256 des six sources déterminantes et des trois JSONL sont dans [tests_a1_a2.json](tests_a1_a2.json). Pour l’émetteur, l’empreinte de la copie image est `232668b16fa6bef70684a4ae68423254e1df533223620d805ed76e74d24f2acb`, contre `fe4a2db545c163a35e85f478c3d5b1bc2aca99f67f4c6203c93f9eaa6a638c42` pour le fichier du dépôt : ce sont bien deux contenus différents.

## 3. A1 — Parcours réel d’un CPM

```mermaid
flowchart TD
    S[LiDAR sémantique et caméra CARLA] --> F[FusionDetector : centroïdes et pistes Kalman]
    F --> V[VehicleAgent : JSON objects/count]
    V --> R[ROS : /carla/hero/perceived_objects]
    R --> REC[Recorder : ajoute ref_lat/ref_lon/ref_heading]
    REC --> SHM[/dev/shm/perceived_0]
    SHM --> CPP[CarlaPerceptionService de l'image]
    CPP --> B[buildCpm : vanetza::asn1::r2::Cpm]
    B --> ENC[Conversion en octets par Vanetza]
    ENC --> CAP[PacketCapture : GeoNet + BTP-B + CPM]
    CAP --> TX[Interface DCC / émission radio simulée]
    CAP --> UDP[Copie locale UDP 9602]
    UDP --> BR[cpm_os_bidge.py]
    BR --> RAW[ROS : /simulator/vehicle2/cpm ByteMultiArray]
    RAW --> LOG[Recorder : ros-messages.jsonl]
```

1. `FusionDetector` traite les points LiDAR dans leur repère local, regroupe par `object_idx` sémantique et utilise aussi l’API des acteurs CARLA. Il produit des pistes, pas une sortie validée de réseau PointPillars. Le suivi utilise un pas fixe `dt=0.1` et une association au plus proche.
2. `VehicleAgent._run_detection` choisit le détecteur sémantique lorsqu’il existe, puis publie `{'objects': ..., 'count': ...}`. Ce message String n’a pas de Header ROS ni de date de mesure propre aux objets.
3. Le `Recorder` du scénario intégré reçoit ce topic, ajoute les dernières coordonnées GPS et le cap du véhicule `hero`, puis écrit un fichier JSON partagé. Cette adaptation vient du runner ; la publication ROS seule n’alimente pas automatiquement Artery. Le JSONL journalise le message ROS **avant** cet enrichissement : les `ref_*` ne figurent donc pas dans cette entrée enregistrée.
4. `CarlaPerceptionService` détermine `/dev/shm/perceived_N` depuis le nom du nœud. Il extrait les nombres avec des expressions régulières, puis appelle `buildCpm`. S’il n’existe aucun objet, il n’émet aucun CPM dans cette implémentation.
5. Le constructeur crée un `vanetza::asn1::r2::Cpm`, avec management container, originating vehicle container et perceived object container. `sendCpm` place ce type dans un `byte_buffer_impl<asn1::r2::Cpm>`, puis appelle `request` avec BTP CPM, GeoNetworking SHB et ITS-G5.
6. La conversion des couches par Vanetza produit les octets capturés. La copie UDP est envoyée par `PacketCaptureRequestInterface` **avant** `mInner->request(...)`. C’est une preuve d’encodage/copie d’émission, pas une preuve de réception radio distante ou de traitement F2MD.
7. Le bridge ROS CPM reconstruit une liste d’octets dans `ByteMultiArray`. Il ne décode ni GeoNetworking, ni BTP, ni ASN.1. Son nom de topic utilise un slot d’export : `vehicle2` ne signifie pas nécessairement le deuxième véhicule SUMO. Dans les traces, le CPM porte la station 88 ; le décalage de slot vient notamment de la RSU créée auparavant.

**Fragilité supplémentaire :** le passage par `write_text` et `ifstream` n’est pas atomique et ne transporte pas de numéro de trame commun. Une lecture pendant l’écriture ou une référence GPS plus récente que la perception sont possibles. Aucun incident précis de ce type n’est démontré par les seules traces retenues.

## 4. A1 — Champs effectivement produits et pertes d’information

| Champ | Perception / ROS | Affectation dans le constructeur R2 | Diagnostic |
|---|---|---|---|
| Station | Fournie séparément par Artery | `getStationId() % 4294967295` | Station 88 dans tous les paquets étudiés ; ce n’est pas `track_id` |
| ID objet | `track_id` stable dans ces traces : 0 et 1 | Compteur 1…10 réinitialisé à chaque message, L279–286 | Identité de piste ignorée ; stabilité seulement accidentelle si ordre inchangé |
| Nombre d’objets | `count`, liste de pistes | Maximum 10, compteur calculé depuis la liste encodée | Troncature silencieuse au-delà de dix objets ; deux ici |
| X/Y | Mètres, repère LiDAR relatif | Multiplication par 100, saturation ±327,68 m environ, conversion `long`, L289–295 | Unité cm cohérente avec l’intention ; troncature et repère à corriger/valider |
| Z | Mètres relatifs au LiDAR, placé à z=2,5 m | Même multiplication par 100 et saturation, L297–302 | Z négatif attendu pour points plus bas que le LiDAR ; pas une altitude absolue |
| Vitesse | `vx`, `vy`, `velocity=sqrt(vx²+vy²)` | X = `abs(velocity)*100` borné à ±16383 ; Y = 0, L304–313 | Signe, direction et composante latérale perdus ; `vx` et `vy` ignorés |
| Accélération | `ax`, `ay` absents | Défaut 0, multiplication par 10, limites ±160, L315–324 | Zéro artificiel présenté comme valeur, confiance indisponible |
| Dimensions | `length`, `width`, hauteur absents | X/Y uniquement si valeurs >0, en décimètres, bornées à 255, L326–336 | Dimensions omises dans le flux analysé ; aucune hauteur produite |
| Classe | `class`, `class_id` | Lit `obj_type`, seule la chaîne `vru` active le cas VRU, L175/L343 | Contrat divergent ; défaut passengerCar même pour un futur Pedestrian/Cyclist |
| Date globale | Aucune date de mesure dans String | `countTaiMilliseconds(mTimer->getCurrentTime())`, L231–232 | Horloge Artery ; la configuration fixe son origine au 19/03/2018, pas au jour du fichier |
| Âge de mesure | Non conservé | `measurementDeltaTime=0`, L287 | Affirme une mesure contemporaine sans synchronisation démontrée |
| Référence GPS/cap | Dernier état `hero`, ajouté dans SHM | Latitude/longitude ×1e7 ; cap ×10 | Position/cap proviennent d’un autre callback/instant que les points |
| Confiances | `score=1.0` constant dans FusionDetector | Plusieurs champs utilisent `unavailable` | Le score n’est pas une incertitude physique mesurée |
| Capteurs / région | Aucun ID, FoV ou date de capteur dans String | Aucun SensorInformationContainer ou PerceptionRegionContainer construit | Impossible d’inférer proprement visibilité, portée et absence légitime d’objet |

### 4.1 Repères et vitesses : problème sémantique avant le format

Les coordonnées suivent le LiDAR CARLA : X vers l’avant, Y vers la droite, Z vers le haut selon le code. Les contrôles F2MD commentent un repère ENU et ajoutent directement les distances au repère cartésien TraCI. Aucune transformation explicite reliant ces conventions n’apparaît dans ce chemin. **Multiplier par 100 ne règle pas une différence de repère.** Une spécification commune doit définir origine, orientation, signe Y et transformation vers le repère attendu par les contrôles.

Le Kalman suit des positions relatives dans un véhicule qui bouge. Ses dérivées représentent l’évolution dans ce repère mobile, avec pas fixe ; elles ne sont pas automatiquement des vitesses absolues des objets. Remplacer simplement `velocity` par `vx/vy` conserverait davantage d’information, mais resterait insuffisant sans compensation du mouvement et de la rotation de l’ego, et sans temps de mesure cohérent.

Exemple contrôlé : l’exécution de la méthode originale `get_state` avec VX=−3 m/s et VY=4 m/s donne `velocity=5`. Les affectations C++ actuelles produiraient X=+500 cm/s, Y=0, au lieu du vecteur initial. Ce résultat est un **modèle arithmétique fidèle aux lignes C++**, pas un appel au constructeur C++ compilé.

### 4.2 Valeur absente et zéro réel

Le parseur donne par défaut zéro à `ax`, `ay`, dimensions et autres nombres manquants. Pour les dimensions, le test >0 les laisse absentes ; pour l’accélération, un conteneur est néanmoins créé avec zéro. Ces deux politiques diffèrent. Il faut préserver explicitement l’indisponibilité, sans transformer arbitrairement une absence en mesure.

L’émetteur appelle directement `request` après `buildCpm` ; aucune validation explicite `message.validate()` n’apparaît dans ce chemin. La présence de paquets sérialisés ne constitue donc pas une validation indépendante de toutes les contraintes ASN.1 ou de la sémantique ETSI.

## 5. A1 — Analyse des résultats réels et décodage disponible

Le script [check_a1_a2.py](check_a1_a2.py) a relu les trois JSONL conservés. Chaque paquet est identifié par son topic, ses octets et son SHA-256 dans [tests_a1_a2.json](tests_a1_a2.json).

| Jeu intégré | CPM RAW | Taille paquet | Perceptions ROS | Objets par perception | Station |
|---|---:|---:|---:|---|---:|
| `demo-003` | 38 | 138 octets | 74 | 1 vide + 73 avec deux objets | 88 |
| `run-20261104-193341` | 38 | 138 octets | 74 | 1 vide + 73 avec deux objets | 88 |
| `run-20261105-151425` | 38 | 138 octets | 74 | 1 vide + 73 avec deux objets | 88 |

Dans le run du 5 novembre, les **146 occurrences d’objets ROS** possèdent toutes X/Y/Z, VX/VY, `velocity`, classe et `track_id`. Aucune ne possède longueur, largeur, hauteur, accélération X/Y, `obj_type`, `timestamp`, `sensor_id` ou `point_count`. Toutes sont de classe `Car`. La perte des classes VRU est donc démontrée par le contrat et l’exemple contrôlé, pas par une présence réelle de piéton dans ce run.

Plages mesurées le 5 novembre : X 5,164…16,287 m ; Y −0,838…2,505 m ; Z −1,719…−1,412 m ; VX −0,060…0,980 m/s ; VY −1,019…0,978 m/s ; norme 0…1,167 m/s. Les vitesses latérales et certains signes sont donc bien présents en entrée et perdus par l’affectation d’émission. Ces plages concernent les messages ROS, **pas des champs ASN.1 décodés**.

### 5.1 Premier paquet du 5 novembre

- Source : `results/integrated/run-20261105-151425/ros-messages.jsonl`, premier enregistrement du topic `/simulator/vehicle2/cpm`.
- Copie complète : [cpm-first-geonet-btp.bin](cpm-first-geonet-btp.bin), 138 octets.
- Charge applicative extraite : [cpm-first-application.uper](cpm-first-application.uper), 94 octets ; le suffixe désigne l’encodage attendu, sans certifier son décodage.
- SHA-256 du paquet complet : `d5560371506c072419616e094d5c344101b678985a949e4e14e0c2caa27567da`.
- GeoNetworking : longueur de charge annoncée 98 octets, cohérente avec 4 BTP + 94 applicatifs.
- BTP-B : port destination 2009 à l’offset 40 ; information de port 0.
- En-tête ITS extrait à l’offset 44 : `02 0e 00 00 00 58`, soit version numérique 2, message ID 14, station 88.

Ces offsets sont applicables à **ces captures SHB sans enveloppe de sécurité**, selon l’interface de capture conservée. Ils ne constituent pas un parseur général pour tout paquet GeoNetworking. Les deux formats de CPM étudiés utilisent version=2/message ID=14 : **cet en-tête ne distingue pas R2 du format historique**. La preuve R2 vient du constructeur et de son type d’encodage ; le corps de ce paquet n’a pas été décodé indépendamment.

### 5.2 Décodage ASN.1 : Analyse incomplète

Le contrôle `docker ps` échoue : le tube `dockerDesktopLinuxEngine` est absent. Le moteur n’a pas été démarré. `asn1tools` et `pycrate_asn1rt` ne sont pas disponibles dans `C:\Python38\python.exe`. Aucune installation n’a été faite. Aucun décodeur improvisé n’a été utilisé pour annoncer des valeurs d’objets.

Restent à obtenir : le décodage R2 complet des 94 octets, la validation des contraintes, le résultat du décodeur historique sur les mêmes octets et le détail des conteneurs présents. Les deux binaires sauvegardés rendent ce futur test possible sans relancer CARLA ou SUMO. On ne peut pas associer avec certitude chaque CPM au message de perception correspondant par simple proximité en temps mural : la date de mesure partagée manque.

## 6. A2 — Adaptateur annoncé et chaîne interrompue

### 6.1 Ce que le mémoire annonce

Le mémoire, page PDF 41 / page imprimée 33, §3.2.6, annonce un adaptateur qui extrait identifiants, positions, vitesses, dimensions et classification du PerceivedObjectContainer R2, puis les réencapsule dans le format historique de F2MD. L’extrait conservé est `results/audit-support/pdf-main/page-041.txt`. Cette annonce documentaire ne prouve pas la présence du composant dans l’image distribuée.

L’audit précédent n’a identifié ni adaptateur raccordé, ni classe `CpmR2ToR1`, ni conversion effective dans les sources et bibliothèques inspectées de l’image. La recherche ciblée de cette phase dans les sources locales utiles et les copies image (`CpmR2`, `R2ToR1`, `r2_to_r1`, conversions/adaptations CPM) n’a pas révélé cette fonction. Des occurrences de `convertible::byte_buffer_impl` sont des **conversions structure → octets**, pas des conversions R2 → historique.

**Verdict : adaptateur annoncé, mais non retrouvé et non démontré dans la version exécutée documentée.** Cela ne prouve pas qu’il n’existe dans aucune autre branche ou image du projet de Sarra. Sa localisation dans un environnement différent reste « Analyse incomplète ». Le moteur arrêté ne permet pas une nouvelle vérification du conteneur aujourd’hui.

### 6.2 Trois niveaux de rupture à distinguer

**Rupture 1 — configuration intégrée.** Dans `results/integrated/run-20261105-151425/services.xml`, les services véhicule sont CarlaCaService, CamUdpExportService et CarlaPerceptionService, avec listener CPM 2009. `services-rsu.xml` contient uniquement RsuCaService sur 2001. Aucun F2MD n’y est chargé. Il n’existe donc pas d’appel CPM → F2MD à attendre dans ce run, même si les CPM sont encodés et exportés.

**Rupture 2 — entrée de F2MD lorsqu’il est activé.** Le diagnostic historique `results/f2md-probe/probe.ini` active explicitement `services-f2md.xml` pour node1 avant la règle générique. Ce XML contient F2MD_CPService avec listener 2009 : le port n’est donc pas l’obstacle principal de ce diagnostic. Mais `F2MD_CPService::indicate`, L208, instancie :

```cpp
Asn1PacketVisitor<vanetza::asn1::Cpm> visitor;
const vanetza::asn1::Cpm* cpm = boost::apply_visitor(visitor, *packet);
if (cpm) {
    CpmObject obj = visitor.shared_wrapper;
    // ... mF2MDFacility.onCPM(msg, ...)
}
```

L’émetteur utilise `vanetza::asn1::r2::Cpm`. Il n’existe ici ni visiteur R2 ni conversion explicite avant le `CpmObject` historique. **Le premier point de rupture de contrat se situe à la matérialisation du CPM reçu par le visiteur**, avant `F2MD_CPFacility::onCPM` et `CpmChecks::CpmChecksum`.

Un décodeur historique n’est pas un adaptateur. Sans essai sur les octets, on ne peut pas affirmer s’il retourne systématiquement null, échoue sur une contrainte, lève une exception ou interprète accidentellement certains bits. Les traces historiques de compatibilité montrent zéro entrée CPM_RX utile et aucune alerte ; elles concordent avec une chaîne interrompue, mais n’en donnent pas le diagnostic interne exact.

**Rupture 3 — contrôles après une future conversion.** Même si un CPM historique est construit, les contrôles attendent des informations/semantiques absentes ou incohérentes : FoV des capteurs, identité temporellement stable des objets, distances dans le repère attendu et intervalles temporels corrects. Un adaptateur qui supprime les informations de perception sans adapter les contrôles produirait des décisions non interprétables.

Le propre récepteur `CarlaPerceptionService::indicate` de l’image utilise lui aussi le visiteur historique, L77. La dissymétrie émission R2 / réception historique dépasse donc F2MD.

### 6.3 Comparaison des structures et règles de conversion nécessaires

Le terme « R1 » ci-dessous désigne le **schéma historique de cette image**, sans affirmer une conformité à une édition normative indépendante.

| Information | Émetteur R2 observé dans les sources | Structure attendue par F2MD | Travail requis |
|---|---|---|---|
| Type C++ | `vanetza::asn1::r2::Cpm` | `vanetza::asn1::Cpm` / `CpmObject` historique | Décodage R2 puis construction typée explicite ; aucun cast mémoire |
| Enveloppe | `payload.managementContainer` + `payload.cpmContainers` | `cpm.cpmParameters` | Déplier les WrappedCpmContainer et traiter leurs CHOICE |
| Référence géographique | `managementContainer.referencePosition` | `cpmParameters.managementContainer.referencePosition` | Préserver valeurs, indisponibilités et conventions |
| Date | `managementContainer.referenceTime`, INTEGER | `cpm.generationDeltaTime`, modulo 65536 ms | Réduction explicite pour le schéma ancien ; conserver un temps complet séparé pour le détecteur |
| Station véhicule | OriginatingVehicleContainer avec `orientationAngle` | `stationDataContainer`, `originatingVehicleContainer.vehicleOrientationAngle` | CHOICE/pointeurs optionnels ; ne pas inventer un cap absent |
| Liste d’objets | Wrapped PerceivedObjectContainer ; `perceivedObjects.list` | `perceivedObjectContainer->list` + compteur historique | Mettre à jour liste et compteurs, préserver les limites documentées |
| ID objet | `objectId` optionnel, Identifier2B | `objectID` utilisé pour retrouver l’objet dans l’historique | Conserver l’ID de piste stable par station ; politique explicite si absent |
| Position | `position.x/yCoordinate`, Z optionnel | `xDistance`, `yDistance` et champs historiques disponibles | Unités et repère définis ; gestion explicite des pertes de champs |
| Vitesse | `Velocity3dWithConfidence`, CHOICE cartésien ici | `xSpeed`, `ySpeed` | Copier le vecteur correctement transformé, pas sa seule norme |
| Accélération | CHOICE cartésien | Champs historiques optionnels comme `xAcceleration` | Faire correspondre unité, axe et indisponibilité |
| Dimensions / classe | Options `objectDimensionX/Y`, liste de classes | Champs historiques de l’objet ; contrôles utilisant aussi des paramètres globaux | Vérifier ce que les contrôles consomment réellement, pas seulement ce qui est copié |
| Capteurs | SensorInformationContainer / PerceptionRegionContainer non construits ici | `sensorInformationContainer` utilisé par distancePlausibility | Traduction sémantique explicite ou verdict « non évaluable » ; aucune couverture reconstruite arbitrairement |
| Temps de mesure | `measurementDeltaTime` forcé à zéro | Association/historique fondés sur dates et IDs | Transporter la vraie date avant conversion et tester vieillissement |

Le mémoire explique également, dans ses limites, que l’adaptateur écarte des conteneurs propres à R2. **Cette perte doit être conciliée avec le contrôle de FoV**, qui ne sait actuellement pas interpréter leur absence comme une impossibilité d’évaluer.

## 7. A2 — Défauts F2MD à traiter avant toute conclusion de détection

### 7.1 Capteurs absents : rejet induit par le contrôle

Dans `F2MD_CPService.cc:L544`, la génération native des informations capteurs est désactivée par `if(false) for(...)`. Dans `CpmChecks.cc:L94–96`, leur absence est remplacée par `dummySIC = {}`.

`distancePlausibility`, L287 et suivantes, initialise `CheckResult=false`. Avec zéro capteur, aucun polygone de FoV n’est construit ; aucun passage dans la boucle des polygones ne modifie ce booléen. La fonction retourne `!CheckResult`, donc **1, c’est-à-dire un échec**, dès qu’un objet est effectivement vérifié dans ces conditions. C’est une conséquence du code, indépendante d’une attaque réelle. Ce raisonnement statique ne constitue pas une exécution de la fonction C++ complète.

Réactiver simplement le bloc de capteurs ne suffit pas : le code utilise `sensorID` comme type de capteur (`CpmChecks.cc:L304`), fixe une portée à 150,0 puis la divise par 10 pour les points du polygone (L308, L329–334), et ne renseigne les variables de FoV que dans le cas radar. Pour un ID non reconnu, des variables locales peuvent rester non initialisées. La description physique du capteur, son identité et ses unités doivent être séparées et testées.

### 7.2 Temps tronqué et retour modulo

`CpmChecks.cc:L117` calcule :

```cpp
long delta_Time = (curCPM_refTime - oldCPM_refTime) / 1e3;
```

Le résultat est stocké dans un entier. Un intervalle de 100 ms devient 0 s. Les contrôles de cohérence reçoivent donc zéro pour ces messages rapprochés. Le temps historique boucle par ailleurs à 65536 ms (`F2MD_CPService.cc:L408`). Sans déroulement, le passage 65500 → 50 donne environ −65 s après troncature, au lieu de +0,086 s.

Correction proposée : garder un temps complet/monotone pour l’historique et un `double` en secondes ; si seul le champ modulo existe, dérouler les dates par station avec une politique explicite sur retard, réordonnancement et vieillissement. Une simple soustraction signée ne convient pas.

### 7.3 Distances entières et géométrie

`CpmChecks.cc:L131–133` ajoute `po->xDistance.value / 100` et `po->yDistance.value / 100` à la position ego. Avec les champs entiers ASN.1 et le littéral entier 100, la division tronque les centimètres **avant** l’affectation au double. Exemple : 123 cm devient 1 m ; −123 cm devient −1 m. Utiliser 100.0 corrigerait la précision numérique, mais pas l’absence de transformation de repère décrite en A1.

Le contrôle de vitesse ne doit pas être accusé à tort d’un simple mélange m/s–cm/s : `speedPlausibility` compare à `MAX_PLAUSIBLE_SPEED*100`. Le défaut principal côté émetteur est la signification du vecteur transmis.

### 7.4 Le paramètre 30 % ne prouve pas une attaque observée

`F2MD_CPService.cc:L625` impose `CP_LOCAL_ATTACKER_PROB=0.3`, et L631 impose `START_CPM_ATTACK=1.0`, en contournant les défauts NED. Le diagnostic natif conserve un nœud `LocalAttacker prob=0.3` et deux nœuds Genuine. Le type d’attaque par défaut reste Genuine : aucun AddObj/DropObj contrôlé n’est prouvé par ces seules traces.

Précision tirée de `F2MD_CPFacility::induceMisbehavior` : le code compare le ratio cumulé de nœuds attaquants à la valeur 0,3. **Il ne réalise pas un tirage de Bernoulli indépendant à 30 % pour chaque message ou chaque nœud.** Ce paramètre est donc un objectif de proportion dans cette implémentation, malgré son nom « PROB ». Il faut consigner séparément configuration demandée, rôle effectivement attribué et manipulation réellement exécutée.

### 7.5 Journaux et gestion des erreurs

L’appel `onCPM` dans le service est entouré de catches qui ramènent `mLastCheckfailed` à zéro en cas d’exception, L240. Une erreur de traitement peut ainsi être confondue avec un résultat sans anomalie. La génération du rapport complet d’autorité est désactivée par `if(false && checkfailed...)` dans la facility L220. Les fichiers d’alerte ne portent pas l’identité du récepteur dans leur nom et peuvent s’écraser.

Ces défauts imposent des états distincts : reçu, décodé, converti, validé, contrôlé, non évaluable, erreur, anomalie. Une erreur de conversion ne doit pas devenir un verdict Genuine.

## 8. Résultats des tests et portée exacte

Les nouveaux contrôles sont courts, locaux et sans réseau. Aucun `probe_f2md.py`, runner intégré ou scénario OMNeT++ n’a été exécuté pendant cette phase.

| Contrôle | Résultat | Ce qu’il établit / ne couvre pas |
|---|---|---|
| Enveloppes des trois jeux intégrés, 3 contrôles | 3/3 réussis | 38 paquets par jeu, longueurs cohérentes, port 2009, en-tête ITS commun ; pas de décodage des objets |
| Champs manquants dans les trois jeux, 3 contrôles | 3/3 réussis | Absence réelle des dimensions, accélérations, type attendu, date et ID capteur dans les objets ROS |
| Méthode originale `KalmanTracker.get_state` isolée | Réussi | VX/VY signés, norme et ID de piste bien produits ; aucun capteur lancé |
| Modèle des affectations C++ vitesse/ID/classe | Réussi | Perte reproductible sur un exemple contrôlé ; constructeur compilé non exécuté |
| Modèle des conversions temporelles et division entière | Réussi | 100 ms → 0 ; 123 cm → 1 m ; problème du modulo ; ne teste pas tout le détecteur |
| Méthode originale `_publish_cpm_raw`, messages/publisher factices | Réussi | Conservation exacte des 138 octets ; pas de test du middleware ROS ni du socket UDP |
| Contrat statique émetteur R2 / visiteur historique | Réussi | Dissymétrie de types dans les sources ; aucun rejet de décodeur mesuré |
| Accès au moteur Docker | Indisponible | Tube du moteur absent ; aucune inspection active de l’image possible |
| Recherche de décodeurs Python locaux | Indisponibles | `asn1tools` et `pycrate_asn1rt` absents ; aucune installation |
| Décodage complet R2 et historique comparé | **Analyse incomplète** | Charges applicatives extraites et conservées pour l’essai ultérieur |

Total des assertions du script : **11 réussies, 0 échouée**. Les indisponibilités et travaux incomplets ne sont pas comptés comme des tests de décodage réussis. Les résultats détaillés, les exemples numériques et les empreintes sont dans [tests_a1_a2.json](tests_a1_a2.json).

### Diagnostics antérieurs réutilisés, sans les relancer

| Diagnostic existant | Observation conservée | Interprétation autorisée |
|---|---|---|
| `results/f2md-probe/` | Émetteur R2 ; F2MD actif sur node1 ; RX/TX sans entrée utile ; aucune alerte | Compatibilité non démontrée ; point de contrat suspect identifié au visiteur |
| `results/f2md-native-probe/` | 114 entrées RX utiles, 76 checkfailed>0, 38 fichiers d’alerte | Le chemin historique appelle les contrôles ; aucune validation de R2 ni de précision statistique |

Les listes JSON finissent par un objet `{}` : il est exclu des comptages historiques. Les 38 fichiers ne correspondent pas nécessairement à 38 décisions uniques, puisque les noms peuvent être partagés entre récepteurs. Le ratio 76/114 n’est ni un TPR ni un FPR faute de vérité terrain d’attaque exploitable. L’absence de capteurs explique un mécanisme de faux signalement ; le détail par bit n’est pas conservé pour attribuer exhaustivement les 76 décisions à cette seule cause.

### Différences entre le 4 et le 5 novembre

Les tests de cette phase retrouvent le même volume CPM, la même taille et la même station émettrice dans les trois jeux : cela ne prouve pas l’identité des corps ASN.1 ou de la cinématique perçue. L’audit précédent établissait 113 CAM typés le 4 contre 115 le 5, et une erreur maximale de synchronisation conservée de 1,97 µm contre 5,65 cm. Ces différences ne prouvent aucune correction de l’adaptateur CPM. Le contrat incomplet et le format du récepteur restent les mêmes dans les sources conservées. Les horodatages de fichiers datés novembre ne doivent pas non plus être pris pour l’origine temporelle configurée des CPM.

## 9. Corrections proposées — aucune appliquée

### Priorité 1 : rendre la preuve de format vérifiable hors simulation

1. Rendre accessibles les schémas et bibliothèques exacts de l’image documentée et leurs empreintes. Préparer un petit exécutable de décodage hors ligne, sans démarrer de scénario, utilisant le décodeur R2 de cette version de Vanetza.
2. Décoder `cpm-first-application.uper`, exporter la structure complète, vérifier les contraintes et consigner les octets consommés/restants. Tester aussi les 38 charges du corpus et quelques entrées tronquées. Le même corpus doit être présenté au décodeur historique pour relever précisément son comportement.
3. Mettre en cohérence les sources versionnées avec les sources effectivement compilées. La source historique du dépôt ne doit pas être présentée comme le constructeur R2 de l’image.

Critère de sortie : un paquet conservé est décodé avec ses valeurs, ses options absentes, ses unités et sa version de schéma, sans ambiguïté avec une simple extraction d’en-tête.

### Priorité 2 : corriger le contrat de perception puis l’émission R2

4. Définir un schéma JSON explicite et versionné, avec `track_id`, instant et trame de mesure, repère, pose ego synchronisée, VX/VY, disponibilité des accélérations/dimensions et description des capteurs. Préférer un parseur JSON avec validation à des expressions régulières. Écrire le snapshot de manière atomique.
5. Conserver des IDs d’objets stables par émetteur, gérer expiration/réutilisation et dépassement de capacité. Transformer les positions et vitesses dans le repère retenu ; corriger le temps du suivi et le mouvement ego avant d’annoncer des vitesses absolues.
6. Mapper `class/class_id` vers les classes ASN.1 ; ne plus dépendre d’un `obj_type` absent. Préserver l’indisponibilité des dimensions/accélérations. Ajouter les informations capteurs/régions réellement disponibles et l’âge de mesure réel. Valider le message avant émission, avec journal des erreurs.

Critère de sortie : un exemple contenant mouvement latéral, vitesse négative, VRU et champ indisponible traverse JSON → R2 → décodage sans perte silencieuse ; un test de déplacement ego vérifie le sens physique des vitesses.

### Priorité 3 : implémenter et raccorder l’adaptation avant les contrôles

7. Dans le récepteur, décoder explicitement `asn1::r2::Cpm`, valider et appeler une fonction de conversion documentée, par exemple `convertR2ToLegacy`. Construire une nouvelle structure historique avec gestion de propriété des pointeurs ASN.1 ; aucun cast ou réinterprétation des octets.
8. Préserver station, référence et IDs ; mapper les conteneurs/options ; convertir les dates avec gestion du modulo. Produire un rapport des champs perdus. Pour une donnée nécessaire à un contrôle mais indisponible, rendre le contrôle non évaluable plutôt que fabriquer une valeur.
9. Corriger le récepteur CPM de CarlaPerceptionService également. Charger F2MD explicitement dans une future configuration de test dédiée et vérifier les listeners 2009 ; la démonstration conservée n’en charge aucun.

Alternative architecturale ultérieure : porter F2MD vers un modèle interne indépendant du schéma R1/R2. Cette option peut éviter certaines pertes, mais son ampleur dépasse une simple conversion. La prochaine correction doit choisir et documenter l’interface retenue.

Critère de sortie : sur un corpus figé, le décodeur R2, l’adaptateur et `onCPM` sont atteints et comptés séparément ; l’objet historique résultant a les valeurs attendues et les informations perdues sont visibles.

### Priorité 4 : rendre les contrôles et résultats interprétables

10. Passer les calculs temporels en flottant, dérouler les dates, utiliser les divisions par 100.0 et définir une transformation géométrique cohérente. Corriger la description de FoV, la confusion ID/type et la portée ; ne pas réactiver aveuglément le bloc désactivé.
11. Rétablir une configuration effective des rôles/attaques. Pour un cas sain, imposer et vérifier zéro manipulation réelle ; tracer le rôle attribué au lieu de se fier au répertoire `GENUINE`. Le paramètre 0,3 ne doit plus être caché dans le code.
12. Séparer anomalies, erreurs et contrôles non évaluables ; journaliser chaque contrôle, station émettrice/réceptrice, ID objet et date. Éviter l’écrasement des fichiers. Réserver toute mesure TPR/FPR à une phase avec vérité terrain et scénarios contrôlés.

Critère de sortie : un CPM sain sans description de capteur ne déclenche plus automatiquement une accusation de distance ; une entrée impossible à décoder/converter n’est jamais comptée comme Genuine. Des tests unitaires ciblés doivent couvrir les intervalles de 100 ms, le retour modulo, les coordonnées centimétriques et les options absentes.

## 10. Livrables, reproduction et limites restantes

Nouveaux fichiers :

- [RAPPORT_A1_A2.md](RAPPORT_A1_A2.md) : ce rapport.
- [check_a1_a2.py](check_a1_a2.py) : contrôles hors ligne, bibliothèque standard uniquement pour les opérations exécutées.
- [tests_a1_a2.json](tests_a1_a2.json) : résultats détaillés, champs observés, en-têtes des 114 captures et empreintes.
- [cpm-first-geonet-btp.bin](cpm-first-geonet-btp.bin) : premier paquet du 5 novembre, 138 octets.
- [cpm-first-application.uper](cpm-first-application.uper) : charge applicative extraite, 94 octets.

Reproduction des seuls contrôles réalisés, depuis la racine du dépôt :

```powershell
C:\Python38\python.exe results/phase1/check_a1_a2.py
```

Cette commande réécrit uniquement les preuves de cette phase ; elle ne lance ni Docker ni simulation. Les assertions utilisent des captures et sources existantes : elles documentent leurs propriétés, sans remplacer un test d’interopérabilité avec un récepteur indépendant.

**Analyse incomplète** pour : décodage complet des objets R2 ; résultat exact du décodeur historique sur les mêmes octets ; localisation d’une éventuelle autre version de l’adaptateur ; correspondance temporelle perception/CPM par objet ; vérification dynamique des repères ; validation normative complète ; attribution détaillée des alertes historiques. Les preuves disponibles pour chacun de ces sujets sont indiquées ci-dessus.

A1 est documenté jusqu’à l’encodage et à la capture, avec les limites de contenu identifiées. A2 établit la rupture de configuration et de contrat de type, ainsi que les obstacles internes aux contrôles ; sa validation dynamique de décodage reste ouverte. **Le travail s’arrête ici, après production du rapport, sans appliquer les corrections proposées.**
