# Évaluation de la génération de tests avec Qwen

Le modèle local Qwen 2.5 0.5B Instruct a reçu les routes et les règles métier sans les huit scénarios de référence. Les dix appels, leurs paramètres et leurs réponses sont dans le [journal des prompts](prompt-journal.json). Quatre sorties ont été refusées par le générateur. Six ont pu être transcrites en JUnit, ce qui mesure la validité du format, indépendamment de la qualité des tests.

Trois des six scénarios au format valide ont été exécutés sans correction. Deux ont [échoué sur le code intact](qwen-rejected-contract.json). L’un attendait une réponse 201 avec un mock Inventory qui renvoyait 404. L’autre attendait un résultat métier tout en omettant le mock nécessaire à l’appel Inventory. Les trois autres sorties contenaient des incohérences relevées à la lecture, par exemple une quantité positive proposée pour tester le rejet de la quantité zéro.

Le [scénario brut retenu](qwen-raw-contract.json) vérifie la création et la relecture d’une commande de dix unités. Le mock fournit une réservation cohérente. Le scénario ne vérifie cependant pas le montant. La [suite après relecture](reviewed-contract.json) contient trois scénarios. La relecture a corrigé le statut de la réservation réussie, ajouté une assertion sur le total, fourni le mock du stock insuffisant et corrigé le cas de quantité nulle.

| Mesure sur H2 | Scénario brut retenu | Suite après relecture |
| --- | --- | --- |
| Exécutions stables sur le code intact | 3/3 | 3/3 |
| Mauvais total | Passe malgré le défaut | Détecté |
| Mauvaise route | Détecté | Détecté |
| Mauvais champ JSON | Détecté | Détecté |
| Mauvais statut en cas de panne réseau | Passe malgré le défaut | Passe malgré le défaut |
| Validation de quantité supprimée | Passe malgré le défaut | Détecté |

Le script Python construit les vérifications de méthode, de route et de corps HTTP à partir du contrat fixe. L’IA choisit les données et les réponses simulées. La panne réseau reste un cas à couvrir dans la suite IA. À titre de référence, la suite initiale couvre les cinq défauts et les vingt tests de `mvn verify` ont réussi lors de cette mise à jour.

## Rejouer la comparaison

```powershell
powershell -ExecutionPolicy Bypass -File scripts/demo-faults.ps1 -AiContract demo-results/ai-generation/qwen-raw-contract.json -StabilityRuns 3
powershell -ExecutionPolicy Bypass -File scripts/demo-faults.ps1 -AiContract demo-results/ai-generation/reviewed-contract.json -StabilityRuns 3
```

Chaque exécution affiche le dossier contenant les journaux Maven et les rapports JUnit des défauts détectés. Cette comparaison a été effectuée sur H2. Le moteur Docker était indisponible pendant la vérification de cette version.

## Vérification du prompt général

Le prompt général et les règles métier séparées ont fait l’objet de [six nouveaux appels](general-prompt-journal.json). Le [scénario brut de quantité nulle](general-prompt-zero-quantity.json) attend HTTP 400, aucune commande enregistrée et aucun appel à Inventory. Les essais ciblant le stock insuffisant et la commande réussie ont encore proposé un mock manquant ou incohérent.
