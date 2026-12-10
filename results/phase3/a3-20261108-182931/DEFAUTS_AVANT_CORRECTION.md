# A3 — défauts confirmés avant modification

8 novembre 2026. Base Git `4e66cb10cf0363ad1737eea992ecdfc89230c43b`.
La branche initiale `main` et `fix/cpm-f2md-integration` ont cette même tête.
Branche créée : `a3-temporal-plausibility` ; résultats locaux préservés.

- `CpmChecks.cc`, chemin historique : `long delta_Time = (curCPM_refTime - oldCPM_refTime)/1e3`. Le littéral est flottant, mais l'affectation au **long** tronque : 100/1000 → 0, 1/1000 → 0.
- Les références proviennent de `generationDeltaTime` (modulo 65536), sans déroulement. Exemple 65530 → 94 : différence brute −65436 ms au lieu de +100 ms.
- Le delta objet `timeOfMeasurement` n'intervient pas dans l'intervalle historique : une mesure réémise est traitée comme une nouvelle mesure.
- `speedConsistency` attend module/direction, mais son appel fournit VX/VY. `int angleDelta` tronque encore les valeurs. La cohérence position/vitesse reçoit une composante signée à la place d'une norme ; les positions divisées par 100 utilisent des entiers, tandis que la borne est encore en cm/s.
- `NodeHistoryCpm` stocke les CPM complets par station ; seule la dernière liste est consultée. Un objet absent de la dernière liste perd son antécédent utile ; l'état est mis à jour dans `F2MD_CPFacility::onCPM` même après rejet du contrôle.
- Les horloges de réception `simTime()` et du message modulo sont différentes. La fraîcheur utilise le temps de réception du dernier CPM, pas l'âge de mesure de chaque objet.
- Les contrôles Kalman partagent ce delta tronqué et les contrats de confiance/accélération non validés. Ils restent désactivés dans A3.
- Le chemin **A2 R2** évite ces fonctions défectueuses et n'exécute que la vitesse. Son temps complet est un `long` (64 bits dans cette image Linux, pas un type explicitement portable), conservé hors de `NodeHistoryCpm` ; aucun historique temporel R2 complet n'est développé dans le dépôt.
- `R2ToLegacy::convert` refuse les IDs >255 et les deltas hors ±1500 ms pour respecter le schéma historique. A3 doit utiliser les IDs R2 16 bits et les deltas complets dans un modèle interne, sans inventer de correspondance historique.

Preuves sources : `artery-services/F2MD/mdFiles/mdChecks/CpmChecks.cc`, `artery-services/cpm/R2ToLegacy.h`, et copies de l'image sous `results/audit-support/container-sources/artery/F2MD/` (`F2MD_CPFacility.cc`, `mdBase/NodeHistoryCpm.cc`, `F2MD_CPParameters.h`). Docker 29.2.0 ; image Artery attendue `333eddecf31deda29368a7512074dc959ece026155ced270ebb763c1278fb511`.

Ces constats sont enregistrés avant les corrections. Ils ne sont pas des résultats d'exécution A3.

Constat complémentaire avant correction du header du service : `F2MD_CPService.h` déclare `static F2MD_CPParameters CPparams` au niveau du fichier. Toutes les instances réceptrices de ce module partagent donc les derniers paramètres écrits par `initParams/initialize`, malgré des configurations NED potentiellement différentes. A3 rend cet état propre à l'instance, sans changer les valeurs ni les formules du contrôle de vitesse.
