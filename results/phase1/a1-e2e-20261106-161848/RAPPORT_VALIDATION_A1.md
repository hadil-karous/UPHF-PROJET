# Validation A1 de bout en bout — CARLA / SUMO / ROS 2 / Artery

6 novembre 2026 — branche `fix/cpm-f2md-integration`.

**A1 est validée fonctionnellement de bout en bout sur ce scénario court : 38 CPM réellement émis, capturés dans ROS puis décodés, tous reliés à leur perception source par trame, identifiant et octets exacts.** Cette conclusion ne constitue pas une validation normative complète, une garantie de livraison de toutes les trames capteurs ou une mesure de précision physique de la perception.

## Scénario et preuve d’exécution

Trois véhicules sur Gyrovia, 75 pas SUMO de 50 ms, soit 3,75 s nominales ; 225 positions enregistrées. Le passage final dure 84,1 s en temps mural. Les caméras et LiDAR CARLA sont actifs : 74 callbacks caméra, 74 callbacks LiDAR brut, 74 instantanés FusionDetector. Les deux processus du scénario terminent avec le code 0.

Le core instrumenté est conservé dans `build/`, avec son manifeste et ses empreintes. [La cartographie mémoire du processus](attempt-02/artery-memory-maps.txt) confirme le chargement de ce core, et l’absence de `libartery_F2MD`. Les services configurés ne comprennent ni F2MD ni scénario d’attaque. Le processus Artery journalise 38 émissions CPM et 52 réceptions R2 validées ; ces dernières sont des observations distinctes des copies locales d’émission reçues par ROS.

Preuves du passage retenu : [exécution](attempt-02/execution.json), [rapport des composants](attempt-02/report.json), [sources exécutées et empreintes](attempt-02/source-hashes.json), [journal Artery](attempt-02/artery.log), [journal ROS](attempt-02/ros.log).

## Comparaisons réussies

| Vérification | Résultat |
|---|---|
| Captures ROS ↔ traces d’émission | **38/38 identiques octet pour octet**, aucune trace d’émission manquante |
| Décodage R2 | **38/38** valides, charge applicative entièrement consommée |
| Objets comparés | **76 couples trame/ID**, sans réattribution d’ID |
| Jointure capteur CARLA ↔ temps SUMO | Écart mesuré **0 s**, vérifié dans la même trame |
| Positions ENU source ↔ ASN.1 décodé | Erreur maximale **0,004939 m** |
| Vitesses ENU source ↔ ASN.1 décodé | Erreur maximale **0,004945 m/s** |
| Recalcul ENU depuis les intermédiaires géographiques sauvegardés | Écart maximal inférieur à **7,2 × 10⁻¹⁰** pour les positions et vitesses |
| Âge de mesure | **110 à 210 ms**, deltas ASN.1 négatifs conformes aux instants source/émission |
| Stabilité du suivi | Piste **0 → acteur CARLA 14**, piste **1 → acteur 15**, aucun changement d’association |
| Données indisponibles | Dimensions, accélérations et IDs capteurs restent absents des objets décodés |

Les erreurs de position/vitesse restent sous la demi-unité de quantification : 0,005 m ou 0,005 m/s. Le recalcul ENU vérifie les conversions avec la géoréférence CARLA enregistrée ; il ne valide pas cette géoréférence par une mesure extérieure.

Chaque comparaison utilise : instantané Fusion → String ROS → JSON joint dans la même trame → JSON effectivement lu par Artery → charge ASN.1 identifiée par SHA-256 → capture ROS décodée. **La trame CARLA est une preuve associée au message ; aucun champ non standard n’a été ajouté à l’ASN.1.**

Exemple réel, trame **1225**, piste **1**, station **88** :

| Champ | Perception ENU | CPM décodé |
|---|---:|---:|
| X, m | −1,646750 | −1,65 |
| Y, m | −13,762366 | −13,76 |
| Z, m | 0,842583 | 0,84 |
| VX, m/s | 0,429335 | 0,43 |
| VY, m/s | −3,246390 | −3,25 |

Pour cet objet : temps CARLA **486,174831767 s**, temps SUMO associé **3,7 s**, émission Artery **3,810276337 s**, `measurementDeltaTime = −110 ms`. Les horloges sont explicitement distinguées ; l’origine TAI configurée dans Artery reste celle du scénario historique de 2018.

Détails reproductibles : [résultat de validation](attempt-02/validation-01/validation.json), [76 comparaisons CSV](attempt-02/validation-01/object-comparisons.csv), [table des trames](attempt-02/frame-times.jsonl), [messages ROS](attempt-02/ros-messages.jsonl). Les charges `.uper`, leurs décodages, les JSON joints et les instantanés Fusion sont conservés dans les sous-dossiers du passage.

## Problème rencontré et modifications

Le premier passage réussissait déjà les 38 comparaisons de paquets. Son contrôle de stabilité attribuait toutefois chaque piste au véhicule détecté le plus proche, même lorsqu’elle était seulement prédite et que son véhicule était momentanément absent du LiDAR. Il produisait ainsi une fausse alerte d’échange d’identité. [Ce résultat initial est conservé](attempt-01/validation-01/validation.json).

Le tracker journalise désormais **l’association effectivement utilisée** et le nombre de mesures manquées, sans modifier l’algorithme d’association. Le comparateur distingue une mise à jour d’une prédiction. Le second passage confirme des associations stables, avec **22 états prédits** pendant des absences intermittentes de détection. Les **11 tests Python** ciblés passent, dont les nouveaux tests d’archivage de la jointure et de traçage des associations : [résultat](unit-tests-02/python-tests.json). Les 34 assertions C++ du constructeur, déjà réussies à l’étape précédente, n’ont pas été relancées : sa logique n’a pas changé.

Les autres changements ajoutent les traces optionnelles, l’archivage des trames et des instantanés, un dossier de sortie configurable, la sélection explicite des bibliothèques sans F2MD et les comptes finaux après arrêt de l’exécuteur ROS. La préparation du shell ROS a également été corrigée pour activer `nounset` après le chargement de Humble.

## Limites et portée de la validation

- Le passage produit **73 trames de perception ROS uniques** sur 74 instantanés Fusion. La dernière trame Fusion, **1226**, n’est pas publiée avant l’arrêt. La publication dépend encore du callback du LiDAR brut : l’exhaustivité des trames capteurs n’est pas garantie. Les 38 CPM capturés sont néanmoins tous entièrement traçables ; ils utilisent 37 trames distinctes, dont une réutilisée.
- Les positions restent des estimations de centroïdes de points visibles ; la référence au sol utilise la boîte connue de l’ego. Les vitesses sont estimées par suivi. Aucune précision physique, couverture capteur, incertitude calibrée ou conformité normative complète n’est revendiquée.
- Le test vivant porte sur deux objets de classe véhicule. Les variantes piéton/cycliste, champs absents et bornes ont été vérifiées dans les tests antérieurs, pas avec de nouveaux acteurs de ces classes ici. Le scénario n’est pas exécuté en temps réel.

**Décision : validation A1 fonctionnelle de bout en bout acquise pour ce scénario et le contrat testé.** La garantie de publication de chaque trame et l’évaluation physique restent ouvertes. Aucun adaptateur F2MD, contrôle de détection ou scénario AddObj/DropObj n’a été activé pendant ce travail.

## Reproduction et préservation

Depuis `D:\ExFMD-CP`, Docker actif et conteneurs du projet déjà préparés :

```powershell
.\scripts\cpm\run-live-validation.ps1
```

Cette commande crée un nouveau dossier horodaté, teste le Python, construit uniquement le composant dans ce nouveau dossier, exécute le scénario puis vérifie les captures. Elle rétablit l’état arrêté des conteneurs qu’elle a démarrés.

Pour refaire uniquement les comparaisons du passage conservé, sans simulation :

```powershell
docker start exfmd-cpm-a1
C:\Python38\python.exe scripts/cpm/validate_live.py --attempt results/phase1/a1-e2e-20261106-161848/attempt-02
docker stop exfmd-cpm-a1
```

Le comparateur crée un nouveau sous-dossier de validation. [Les vérifications de préservation](preservation.json) confirment les images originales inchangées, les anciens core/manifeste/résultats identiques à leurs empreintes, les trois anciens JSONL intacts, et les autres conteneurs inchangés. Les quatre conteneurs ExFMD démarrés pour ce test ont été arrêtés ; après nettoyage, CARLA était revenu au mode asynchrone et à son seul acteur initial. Aucun commit ni push effectué.
