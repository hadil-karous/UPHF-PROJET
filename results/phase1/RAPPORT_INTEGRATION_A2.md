# A2 — Intégration CPM Release 2 → F2MD

6 novembre 2026 — branche `fix/cpm-f2md-integration`. Modifications locales, sans commit ni push.

## Résultat

**Le raccordement R2 → conversion typée historique → facility et contrôles F2MD fonctionne sur le corpus testé et dans le scénario radio dédié.** Il s’agit d’une intégration partielle du détecteur : le contrôle de plausibilité de vitesse est exécuté ; les contrôles de couverture, de cohérence temporelle et de Kalman restent explicitement non évaluables. Aucun verdict global « Genuine » n’est déduit de leur absence.

Preuves nouvelles : `results/phase1/a2-20261106-170909/`. Les anciennes images Docker et les anciens résultats sont conservés. CARLA et ROS n’ont pas été relancés pour A2 : les entrées proviennent des CPM enregistrés, puis sont rejouées par Artery/SUMO.

## 1. Raccordement et conversion

Le récepteur de l’image utilisait `Asn1PacketVisitor<vanetza::asn1::Cpm>`, alias du CPM historique `r1::Cpm`. L’émetteur A1 produit un `r2::Cpm`, avec management et WrappedCpmContainer. Les décodeurs et structures ne sont pas interchangeables.

Le nouveau chemin dans [F2MD_CPService.cc](../../artery-services/F2MD/F2MD_CPService.cc) est :

```text
paquet reçu → extraction des octets applicatifs
→ décodage UPER r2::Cpm et validation
→ conversion champ par champ vers asn1::Cpm historique
→ validation historique
→ F2MD_CPFacility::onCPM
→ CpmChecks::CpmChecksum avec contexte R2
```

Le récepteur décode réellement les octets, même si Artery transporte déjà un objet typé en interne. Le décodage vérifie aussi l’égalité après réencodage ; données tronquées, données supplémentaires et encodages non acceptés par ce contrôle strict sont rejetés comme erreurs techniques.

L’adaptateur [R2ToLegacy.h](../../artery-services/cpm/R2ToLegacy.h) alloue de nouvelles structures ASN.1 avec leurs propres champs et listes. **Aucune réinterprétation mémoire entre les deux schémas n’est utilisée.** L’image originale n’est pas modifiée : le nouveau `libartery_F2MD.so` est construit séparément, à partir des deux unités modifiées et d’un petit service de replay, avec les autres objets existants de l’image.

### Données préservées et limites de représentation

| Information | Conversion appliquée |
|---|---|
| Station et ID objet | Valeurs exactes ; aucun renommage ou modulo des IDs |
| Position X/Y/Z | Centimètres ENU conservés ; Z reste absent s’il manque |
| Vitesse cartésienne | Deux composantes signées conservées en cm/s ; vitesse absente → code historique `unavailable`, jamais zéro inventé |
| Classe | Mapping des enums : passengerCar R2 **5 → historique 3** ; piéton → person/pedestrian ; cycliste et fauteuil distingués selon le sous-profil disponible |
| Référence temporelle | Temps complet conservé dans le contexte et les journaux ; champ historique = `referenceTime % 65536` |
| Date objet | Delta signé conservé ; instant complet de mesure conservé en preuve associée |
| Dimensions / accélérations / âge / IDs capteurs | Copie typée lorsqu’ils sont présents et représentables ; aucune valeur physique créée par défaut |
| Confiances | Conversion des unités et codes d’indisponibilité ; par exemple position **4096 → 102** ; réduction de précision signalée |
| Référence géographique et orientation | Valeurs disponibles copiées ; champs historiques obligatoires non fournis par R2 renseignés comme inconnus/indisponibles |

**Limites bloquantes signalées comme non évaluables :** ID objet supérieur à **255**, ID absent, delta objet hors **−1500…1500 ms**, positions utilisant un code hors plage sans équivalent historique, conteneurs multiples non pris en charge. Le schéma R2 autorise notamment les IDs jusqu’à 65535 ; ils ne sont donc pas tous convertibles sans étendre le modèle du détecteur.

Les autres informations sans mapping validé restent dans le message R2 original sauvegardé et font l’objet de notes : formes/zones capteurs, régions de perception, certains sous-profils, angles et covariance, qualité, position sur carte et attributs véhicule complémentaires. Les journaux conservent aussi les octets historiques réellement produits, permettant de vérifier les classes et autres champs au-delà du résumé JSON.

## 2. Traitement des absences et erreurs

Les modifications de [CpmChecks.cc](../../artery-services/F2MD/mdFiles/mdChecks/CpmChecks.cc) sont isolées au chemin des messages convertis R2. Elles ne remplacent pas les algorithmes historiques :

- Le contrôle de vitesse appelle **la méthode F2MD existante à deux composantes**, avec le seuil existant de 70 m/s. Une vitesse absente ou hors plage n’est pas évaluée.
- Le contrôle de distance/FoV n’est pas appelé lorsque la couverture n’est pas disponible ou n’a pas de conversion validée. Il n’utilise plus un capteur vide qui provoquerait automatiquement un échec.
- Les contrôles temporels et Kalman sont déclarés non évaluables dans ce chemin : l’audit a établi des mélanges vitesse cartésienne/angle, des temps entiers, des unités incohérentes et des contrats de confiance non validés. Les corriger et les valider dépasse cette intégration minimale ; leurs résultats ne sont pas présentés comme des réussites.
- Une erreur de décodage, de conversion ou de contrôle produit un événement **error**, pas `checkfailed=0` suivi d’un classement sain. Une conversion impossible produit **non_evaluable**.

L’instrumentation distingue `receive`, `decode`, `convert`, `control`, `non_evaluable` et les erreurs associées à chaque étape, par récepteur et événement. Les contrôles partiels portent `complete=false` et `no_anomaly_in_evaluated_checks` ; sans contrôle exploitable, le verdict est `non_evaluable`.

Les anciens journaux numériques placés sous `GENUINE` et l’ancien writer d’alertes ne sont pas utilisés comme résultats A2. Ils ne peuvent pas représenter ces états partiels ; **les JSONL structurés A2 sont la référence**.

Enfin, les affectations codées en dur `CP_LOCAL_ATTACKER_PROB=0.3` et `START_CPM_ATTACK=1.0` ont été remplacées par la lecture des paramètres NED. La configuration dédiée fixe la proportion à **0**, le type à Genuine, les mélanges à false et désactive les changements de pseudonyme. Le mode RX seul empêche l’émission historique F2MD et son chemin d’injection.

## 3. Tests réellement exécutés

### Tests C++ et corpus enregistré

**26 assertions C++ réussies**, liées au F2MD recompilé : conversions typées et contraintes historiques, IDs 0/255 et refus de 256, signes et unités, horodatages, classes voiture/piéton/cycliste/fauteuil, données absentes, dimensions présentes, accélération réellement nulle, charges tronquées et supplémentaires. Les tests appellent le véritable `CpmChecks::CpmChecksum`. Un cas unitaire de vitesse latérale au-dessus du seuil vérifie que le contrôle détecte encore une violation ; une exception de contrôle est propagée comme erreur technique. Aucun scénario d’attaque n’est activé par ces tests unitaires.

Le corpus comprend les **38 CPM du 5 novembre** et les **38 CPM du passage vivant A1** :

| Mesure hors simulation | Résultat |
|---|---:|
| Décodages R2 et conversions réussis | **76/76** |
| Messages historiques validés et réencodés/décodés à l’identique | **76/76** |
| Contrôles de vitesse effectivement évalués | **150** |
| Messages entièrement non évaluables faute de vitesse | **1** |
| Anomalies dans les seuls contrôles évalués | **0** |

Les IDs, positions, composantes de vitesse, dates et disponibilités sont comparés au décodage original. Preuves : [unités](a2-20261106-170909/build/unit-tests.json), [76 résultats détaillés](a2-20261106-170909/recorded/summary.json), [construction et empreintes](a2-20261106-170909/build/manifest.json).

### Scénario Artery/SUMO dédié

Le scénario dure **1,5 s simulée**. Un émetteur rejoue dix CPM réels du corpus A1, en conservant leurs octets et horodatages. Deux véhicules chargent explicitement le service F2MD corrigé sur le port BTP 2009. Les données ne proviennent pas d’un nouveau passage CARLA ; ce test vérifie le raccordement radio et logiciel sur des messages déjà tracés.

| Étape observée | Résultat |
|---|---:|
| CPM émis | **10** |
| Réceptions / décodages / conversions / appels de contrôle | **20 / 20 / 20 / 20** |
| Contrôles de vitesse évalués | **36** |
| Messages entièrement non évaluables | **2**, première mesure sans vitesse, reçue par les deux récepteurs |
| Erreurs techniques / conversions rejetées | **0 / 0** |
| Anomalies dans les contrôles évalués | **0** |
| Conversions natives identiques aux octets historiques hors simulation | **20/20** |
| Résultats natifs identiques aux contrôles hors simulation | **20/20** |

Les logs montrent **deux `Node mbType=Genuine prob=0`**, aucun rôle LocalAttacker et aucun fichier d’alerte. La cartographie mémoire confirme le chargement du nouveau module F2MD et l’absence de l’ancien module homonyme. La simulation termine avec le code 0.

Exemple reçu : station 88, objet 0 ; X/Y/Z = **−93 / −260 / 95 cm**, VX/VY = **−32 / 7 cm/s**. La référence complète **448538400310 ms** est conservée ; le champ historique vaut **54838**, le delta objet **−110 ms**, soit un instant de mesure complet de **448538400200 ms**. Les octets R2 et historiques ainsi que les résultats de contrôle sont corrélés par événement et SHA-256.

Preuves : [résultat natif](a2-20261106-170909/native-20261106-162435-077753/result.json), [20 comparaisons exactes](a2-20261106-170909/native-20261106-162435-077753/verification.json), [journal](a2-20261106-170909/native-20261106-162435-077753/artery.log), [bibliothèques chargées](a2-20261106-170909/native-20261106-162435-077753/memory-maps.txt). Les JSONL détaillés se trouvent dans le sous-dossier `events/`.

## 4. Limites et prochaines étapes

**A2 est raccordée et testée pour le domaine représentable, avec un seul groupe de contrôles actif. Le détecteur complet n’est pas validé.** Zéro anomalie de vitesse ne signifie ni que tous les messages sont sains, ni un FPR nul.

Les prochaines étapes sont :

1. Définir un historique interne avec IDs R2 16 bits, temps complet 64 bits et disponibilités explicites, pour dépasser les limites du schéma historique sans renuméroter les objets.
2. Traduire et valider les informations de couverture et leurs repères avant de réactiver la distance/FoV. Ne pas remplacer leur absence par une couverture supposée.
3. Corriger et tester séparément les conventions temporelles, positions/vitesses, accélérations et confiances de chaque contrôle temporel/Kalman avant son activation.
4. Raccorder ensuite ce récepteur au scénario CARLA–SUMO–ROS vivant et définir la publication des décisions partielles/erreurs vers ROS. Les délais, changements de pseudonyme, variantes R2 non couvertes et erreurs techniques au niveau radio restent à tester.

Aucun résultat TPR/FPR ou AddObj/DropObj n’est produit ici. Les scénarios anciens conservent leurs images originales ; la bibliothèque A2 dédiée reçoit des CPM R2 et ne constitue pas une validation de réception des anciens CPM historiques.

## 5. Reproduction et préservation

Depuis `D:\ExFMD-CP`, Docker démarré et conteneur isolé de l’étape A1 disponible :

```powershell
.\scripts\cpm\run-a2-validation.ps1
```

Cette commande crée un **nouveau** dossier `results/phase1/a2-...`, construit uniquement le composant concerné, exécute les unités puis le corpus, et ne lance le scénario natif que si ces étapes réussissent. Elle rétablit l’état arrêté du conteneur qu’elle a démarré. Elle ne démarre pas CARLA/ROS, ne reconstruit aucune image et n’utilise pas les conteneurs des autres projets.

[Sources archivées et empreintes](a2-20261106-170909/source-hashes.json). [Préservation](a2-20261106-170909/preservation.json) : les **609 fichiers de preuve A1** correspondent à leurs empreintes antérieures ; le F2MD original de l’image et les trois images Docker sont inchangés. Les anciens résultats de détection n’ont pas été modifiés. Le conteneur de test a été arrêté ; postgres et pgadmin de l’autre projet restent actifs. Aucun push effectué.
