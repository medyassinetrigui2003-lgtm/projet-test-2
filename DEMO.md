# Démo vidéo : succès et détection de défauts

## Préparation

Ouvrir le projet dans VS Code, un terminal PowerShell et un enregistreur d’écran de votre choix. Aucun fichier vidéo n’est produit automatiquement par ce projet.

Définir `JAVA_HOME` vers votre JDK 17. Les dépendances doivent avoir été téléchargées par une première compilation. Le script utilise le cache Maven local du projet, en mode hors ligne.

```powershell
$env:JAVA_HOME = 'C:/Program Files/Java/jdk-17'
powershell -ExecutionPolicy Bypass -File scripts/demo-faults.ps1 -PauseBetween
```

Ne pas modifier le code ni lancer une autre compilation pendant la démo. Chaque fichier modifié est sauvegardé en mémoire et restauré dans `finally`. Éviter de tuer brutalement PowerShell pendant une mutation.

## Déroulé à enregistrer (environ 5 minutes)

1. **Contexte** : « Deux microservices Spring Boot : commandes et stock. Le sujet est la pertinence des mocks, la détection des défauts d’interface et la stabilité des tests. »
2. **Baseline** : montrer les tests verts. La suite Maven inclut 12 tests de référence et 8 tests générés. Expliquer que les scénarios de panne simulée sont verts parce que le système retourne le statut attendu.
3. **Total incorrect** : le prix n’est plus multiplié par la quantité. Le test nominal devient rouge : 2500 au lieu de 5000.
4. **Route incorrecte** : `reservations` devient `reservation`. Le mock HTTP détecte le défaut d’interface.
5. **Payload incorrect** : `quantity` devient `qty`. Le mock refuse le contrat envoyé.
6. **Erreur mal traduite** : une panne réseau retourne 502 au lieu de 503. Le test détecte le statut incorrect.
7. **Validation supprimée** : une quantité zéro atteint la dépendance alors qu’elle devait être rejetée avant l’appel.
8. **Restauration** : montrer la suite entière redevenue verte. « Un test rouge après injection signifie que le défaut a été détecté. »

Les journaux complets sont conservés dans `demo-results`. Le script s’arrête si une faute n’est pas détectée ou si le build échoue sans échec d’assertion.

## Complément réel, sans mock

```powershell
powershell -ExecutionPolicy Bypass -File scripts/smoke-test.ps1
```

Ce parcours lance les deux JVM et vérifie commande, persistance, total, diminution du stock, erreurs 400/404/409 et indisponibilité réelle du stock (503), puis nettoie ses processus.

## Évaluation de la génération

```powershell
python scripts/generate-integration-tests.py --check
powershell -ExecutionPolicy Bypass -File scripts/demo-faults.ps1 -Generated -StabilityRuns 3
```

Cette exécution régénère la classe JUnit dans une copie de travail et évalue uniquement les tests issus du contrat. Les journaux indiquent le résultat des trois exécutions de référence, de chaque défaut injecté et de la suite après restauration.

Pour montrer la persistance sur un serveur PostgreSQL éphémère, lancer `mvn -pl order-service -Ppostgres-it test` avec Docker démarré. Pour montrer les deux API communiquant sur le réseau Docker, lancer `docker compose up --build --wait`, rejouer les requêtes du README, puis lancer `docker compose down`.

Pour montrer le diagnostic d’un échec réel, conserver le chemin affiché par la campagne et passer le fichier `TEST-01-wrong-total.xml` à `scripts/explain-test-failures.py` avec `--reports` et `--output .tools/diagnostic.md`. L’option `--provider groq` utilise la clé `GROQ_API_KEY` configurée dans l’environnement. L’option `--provider ollama` utilise un modèle local. Le rapport inclut la valeur attendue et la valeur obtenue dans JUnit.

## Périmètre

Cette démonstration couvre les cas présents dans le contrat Orders–Inventory. Concurrence, compensation distribuée et idempotence restent des extensions. La campagne utilise cinq mutations définies à la main pour évaluer les tests générés.
