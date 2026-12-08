# Integration Testing Lab — Spring Boot Microservices

Base pédagogique pour le **Sujet 2 : génération de tests d’intégration**.

## Architecture

```mermaid
flowchart LR
  Client -->|HTTP :8082| Orders[order-service]
  Orders -->|POST reservation :8081| Inventory[inventory-service]
  Orders --> OrdersDB[(H2 orders)]
  Inventory --> StockDB[(H2 inventory)]
```

- **Java 17**, **Spring Boot 3.5.0**, Maven multi-module.
- Inventory : catalogue, prix, consultation et réservation atomique du stock.
- Orders : validation, appel HTTP à Inventory, calcul du total et persistance.
- Chaque service possède sa propre base H2 en mémoire. Les données sont réinitialisées au redémarrage.
- Pas de gateway, découverte de services ou authentification pour cette première étape.

## Prérequis et lancement

Installer un **JDK 17+** et **Maven 3.9+** (ou utiliser la copie locale décrite ci-dessous).

Depuis la racine :

```powershell
mvn clean verify
```

Dans deux terminaux depuis la racine :

```powershell
java -jar inventory-service/target/inventory-service-1.0.0-SNAPSHOT.jar
```

```powershell
java -jar order-service/target/order-service-1.0.0-SNAPSHOT.jar
```

Si Maven a été téléchargé localement pendant la préparation :

```powershell
.\.tools\apache-maven-3.9.11\bin\mvn.cmd clean verify
```

Configuration : `SERVER_PORT` pour chaque service, `INVENTORY_BASE_URL` pour Orders (défaut `http://localhost:8081`).

### Lancer la démo avec Docker Compose

Démarrer Docker en mode conteneurs Linux, puis exécuter depuis la racine :

```powershell
docker compose up --build --wait
docker compose ps
```

Les API sont accessibles sur `localhost:8081` (Inventory) et `localhost:8082` (Orders). Compose attend que les services répondent. Les requêtes de la section suivante fonctionnent aussi avec ces conteneurs. Pour utiliser d’autres ports hôte, définir `INVENTORY_HOST_PORT` et `ORDERS_HOST_PORT` avant le lancement. Les données de la démo restent dans H2 en mémoire.

```powershell
docker compose down
```

## Essayer le parcours

```powershell
Invoke-RestMethod http://localhost:8081/api/products

$order = Invoke-RestMethod -Method Post -Uri http://localhost:8082/api/orders -ContentType 'application/json' -Body '{"sku":"LAPTOP-001","quantity":2}'
$order
Invoke-RestMethod "http://localhost:8082/api/orders/$($order.id)"
Invoke-RestMethod http://localhost:8081/api/products/LAPTOP-001
```

Résultat attendu : commande `CONFIRMED`, total `5000.00`, stock du laptop passant de `10` à `8`.

### Jeux de données

| SKU | Prix | Stock initial |
|---|---:|---:|
| LAPTOP-001 | 2500.00 | 10 |
| MOUSE-001 | 45.00 | 50 |
| SCREEN-001 | 600.00 | 0 |

### Contrats HTTP

| Service | Méthode et route | Réponse |
|---|---|---|
| Inventory | GET `/api/products` | 200, catalogue |
| Inventory | GET `/api/products/{sku}` | 200 ou 404 |
| Inventory | POST `/api/products/{sku}/reservations` | 200, `{sku, quantity, unitPrice}` |
| Orders | POST `/api/orders` | 201 + `Location`, `{id, sku, quantity, total, status}` |
| Orders | GET `/api/orders/{id}` | 200 ou 404 |

Corps de réservation : `{"quantity":2}`. Corps de commande : `{"sku":"LAPTOP-001","quantity":2}`.

Quantité invalide : **400**. Produit inconnu : **404**. Stock insuffisant : **409**.
Erreur HTTP distante ou réponse incohérente : **502**. Indisponibilité réseau/timeout : **503**.
Les erreurs utilisent les Problem Details Spring.

## Tests de départ

```powershell
mvn test
```

- [InventoryIntegrationTest](inventory-service/src/test/java/com/example/inventory/InventoryIntegrationTest.java) : contrôleur + validation + JPA + H2 réels ; rollback entre tests.
- [OrderIntegrationTest](order-service/src/test/java/com/example/orders/OrderIntegrationTest.java) : contrôleur + client HTTP + JPA + H2 réels ; seule la frontière HTTP Inventory est simulée par `MockRestServiceServer`. Aucun service externe ni port fixe n’est nécessaire.
- Les mocks vérifient le chemin, la méthode et le corps du scénario nominal. Les erreurs vérifient qu’aucune commande n’est persistée.
- Cas inclus : succès, validation, produit inconnu, rupture de stock, erreur distante, panne réseau et incompatibilité de contrat.

Ces deux classes écrites à la main servent de référence pour la suite générée.

Pour tester les deux processus réels après compilation :

```powershell
powershell -ExecutionPolicy Bypass -File scripts/smoke-test.ps1
```

Définir `JAVA_HOME` vers le dossier du JDK 17+ avant d’exécuter le script. Il lance directement deux JVM sur les ports 18081/18082, attend leur disponibilité, vérifie la commande, le stock et les erreurs, puis arrête uniquement ses propres processus dans un bloc `finally`. Les ports sont paramétrables. Des exemples manuels figurent dans [requests.http](requests.http).

## Générer et évaluer les tests d’intégration

Le [contrat Orders–Inventory](contracts/orders-inventory.json) définit les routes, le corps de la réservation, les jeux de données et les résultats attendus. Le générateur lit ce fichier et produit huit tests JUnit dans [GeneratedOrderIntegrationTest.java](order-service/src/test/java/com/example/orders/GeneratedOrderIntegrationTest.java). La génération utilise Python 3.10+ et sa bibliothèque standard. Elle fonctionne hors ligne.

```powershell
python scripts/generate-integration-tests.py
python scripts/generate-integration-tests.py --check
mvn -pl order-service '-Dtest=GeneratedOrderIntegrationTest' test
```

- Les mocks générés vérifient la méthode, l’URL complète et le JSON exact de la réservation. Le scénario de quantité invalide vérifie qu’aucun appel Inventory ne part.
- Spring Boot exécute le contrôleur Orders, le client HTTP et la persistance H2. Chaque test réinitialise les attentes du mock et vide la table des commandes.
- Le cas nominal vérifie le total, le statut, l’en-tête `Location` et la relecture de la commande. Les cas d’échec vérifient le statut et l’absence de commande persistée.
- `mvn test` lance les tests de référence et les tests générés déjà présents dans le dépôt. Après une modification du contrat, régénérer la classe puis utiliser `--check` pour vérifier sa synchronisation.

Pour mesurer la stabilité et la détection de défauts avec **la suite générée seule** :

```powershell
powershell -ExecutionPolicy Bypass -File scripts/demo-faults.ps1 -Generated -StabilityRuns 3
```

Le script régénère les tests dans une copie isolée, lance les huit tests trois fois sur le code de référence, puis injecte cinq défauts et vérifie que chacun déclenche l’assertion attendue. La suite complète est relancée après restauration. Le chemin des journaux est affiché en début d’exécution.

### Générer les scénarios avec un agent IA

Le prompt donne des consignes générales de conception de tests d’intégration. L’agent reçoit séparément les routes, les [règles métier](contracts/orders-inventory-rules.md) et le schéma des scénarios. Les huit scénarios de référence sont exclus de la requête. L’option `--spec` permet de fournir une autre version des règles. Le schéma et le générateur JUnit restent adaptés à Orders–Inventory.

Avec un serveur local compatible OpenAI, par exemple llama.cpp avec un modèle instruct chargé, utiliser le port et le nom du modèle affichés par le serveur. Avec Groq, définir `GROQ_API_KEY` et choisir un modèle compatible avec le mode JSON.

```powershell
# Dans un premier terminal, avec llama.cpp et un modèle GGUF
llama-server -m chemin/vers/modele.gguf --host 127.0.0.1 --port 8080 --alias qwen-local
# Dans un deuxième terminal
python scripts/generate-ai-scenarios.py --provider local --port 8080 --model qwen-local
# Ou avec un modèle Groq configuré localement
python scripts/generate-ai-scenarios.py --provider groq --model $env:GROQ_MODEL
```

Avec un petit modèle, `--focus "Successful order with a matching Inventory reservation"` demande un seul scénario. Le serveur local reçoit aussi un schéma JSON. Les assertions restent à vérifier sur l’application.

Le dossier `.tools/ai-generation` contient le journal du prompt et de la réponse, le contrat proposé et le Java généré. Chaque génération peut être conservée dans son propre dossier avec `--output-dir`. Relire les scénarios et leurs mocks, puis les évaluer dans une copie isolée avec la campagne de défauts suivante.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/demo-faults.ps1 -AiContract .tools/ai-generation/ai-contract.json -StabilityRuns 3
```

La campagne exécute la suite générée par l’IA sur le code intact, injecte les cinq défauts un par un et compte ceux qui déclenchent une assertion. Elle relance ensuite la suite après restauration. Conserver le JSON brut, noter les corrections et examiner les rapports de chaque défaut pour distinguer les tests pertinents des tests qui passent avec des assertions incomplètes.

Les [résultats de la démonstration IA](demo-results/ai-generation/README.md) incluent les contrats avant et après relecture ainsi que le journal des prompts.

### Exécuter les tests et corriger les mocks

L’agent générateur reçoit le contrat HTTP et les règles métier, puis produit des scénarios JSON. L’agent exécuteur les convertit en Java, lance Maven/JUnit sur une copie isolée du code de référence et lit le rapport Surefire XML. Un JSON invalide peut être renvoyé au générateur. Après un échec JUnit, seules les incohérences de mock reconnues par l’exécuteur peuvent être corrigées. Les scénarios, données et assertions sont conservés pendant cette correction. Un échec inexpliqué ou un problème de build interrompt l’exécution.

```powershell
python scripts/execute-ai-tests.py --model qwen-local --port 8080 --focus "Confirm and read back a valid order"
```

La limite est d’un essai initial et de trois relances. Le dossier d’exécution, affiché par le script, contient les prompts, les journaux, les rapports JUnit et un résumé JSON. Il contient `validated-contract.json` uniquement si JUnit réussit. Cette sortie peut être passée à `demo-faults.ps1 -AiContract` pour la campagne de défauts, exécutée sans la boucle de correction.

Pour rejouer l’exemple vérifié de correction d’un mock 404, ajouter `--seed-contract demo-results/ai-generation/retry-seed.json`. Qwen a corrigé le mock en une relance et JUnit a confirmé le résultat. Voir le [rapport d’exécution](demo-results/ai-generation/retry-execution-report.json).

### Comparer les modèles Groq

Configurer `GROQ_API_KEY` dans l’environnement et installer Matplotlib. Placer les deux archives [JaCoCo 0.8.13](https://repo.maven.apache.org/maven2/org/jacoco/) dans `.tools/jacoco`, sous les noms `agent.jar` (archive runtime de `org.jacoco.agent`) et `cli.jar` (archive nodeps de `org.jacoco.cli`). L’option `--jacoco-dir` permet de choisir un autre dossier.

Le benchmark exécute par défaut trois répétitions de quatre scénarios par modèle avec le même prompt, le même budget de tokens et sans correction du scénario. En cas de HTTP 429, il peut réessayer la requête jusqu’à deux fois. Il mesure le nombre de scénarios qui couvrent le comportement demandé et réussissent dans JUnit. Seuls ces tests sont figés pour mesurer les lignes et branches du service Orders avec JaCoCo, puis pour rejouer les cinq injections de défauts. Le classement privilégie les défauts détectés, puis les branches, les lignes et le taux de tests pertinents réussis. Les scores de qualité égaux restent ex æquo. Un problème d’API ou de build non mesuré empêche de déclarer un gagnant. Les modèles accessibles peuvent être précisés avec `--models` (maximum trois).

```powershell
python scripts/benchmark-groq.py --repetitions 3 --presentation presentation-ia-integration.html
```

Le script conserve les résultats détaillés, le XML JaCoCo, le journal de la campagne et le graphique `benchmark-matplotlib.png`. Avec `--presentation`, il intègre le graphique au diaporama. Les mesures de référence sur les suites Qwen locales sont présentées séparément des résultats Groq.

Pour recalculer les mesures de référence existantes sans clé Groq, utiliser `python scripts/benchmark-groq.py --local-reference`.

### Exécuter les tests générés sur PostgreSQL

Avec Docker démarré, activer le profil Maven `postgres-it` :

```powershell
mvn -pl order-service -Ppostgres-it test
```

Avec la copie locale de Maven :

```powershell
.\.tools\apache-maven-3.9.11\bin\mvn.cmd '-Dmaven.repo.local=.tools/repository' -pl order-service -Ppostgres-it test
```

Testcontainers démarre PostgreSQL 16 pour les huit tests générés et arrête le conteneur en fin de suite. Le test vérifie que la connexion JDBC utilise PostgreSQL. Le mock HTTP Inventory continue à contrôler les échanges entre services. Le premier lancement télécharge les dépendances Maven et l’image PostgreSQL. La commande standard `mvn test` continue de fonctionner avec H2.

## Intégration continue et explication des échecs

[Le pipeline GitHub Actions](.github/workflows/integration.yml) vérifie que les tests générés correspondent au contrat, exécute les suites Maven sur H2 et PostgreSQL, puis valide une vraie commande entre les deux services sous Docker Compose. Lorsque Maven échoue, le diagnostic ancre son explication dans le rapport JUnit. Les journaux Maven, les rapports XML et le diagnostic Markdown restent disponibles dans les artefacts du job.

Pour ajouter une explication en français par Groq dans la CI, enregistrer une clé active dans **Settings → Secrets and variables → Actions** sous le nom `GROQ_API_KEY`. Puis ouvrir **Actions → Tests d’intégration → Run workflow**, choisir `main` et cocher `diagnostic_ia`. Si Maven produit un échec JUnit, le job envoie à Groq les extraits de rapports nécessaires au diagnostic et conserve le résultat de Maven. Le diagnostic standard fonctionne hors ligne.

Pour expliquer un échec sur sa machine, lancer après le test :

```powershell
python scripts/explain-test-failures.py --reports order-service/target/surefire-reports --output .tools/diagnostic.md
```

Pour utiliser Groq, configurer `GROQ_API_KEY` dans l’environnement puis ajouter `--provider groq`. Pour garder les données en local, démarrer Ollama, télécharger le modèle via `ollama pull qwen2.5:0.5b`, puis ajouter `--provider ollama`. Dans les deux cas, le modèle reçoit le nom du test, l’exception, le message JUnit et la première ligne pertinente de la trace pour les cinq premiers échecs. Par exemple, pour un total attendu de 5 000 et obtenu de 2 500, le diagnostic invite à vérifier la multiplication du prix unitaire par la quantité. Les rapports des défauts injectés sont aussi conservés sous `TEST-*.xml` dans le dossier affiché par la campagne.

## Limites intentionnelles

La réservation distante et l’enregistrement local ne sont **pas** une transaction distribuée : si la base Orders échoue après la réservation, du stock peut rester réservé. Une réponse réseau perdue peut également rendre le résultat ambigu. Pas de retry automatique sur cette opération non idempotente. Compensation (saga) et clés d’idempotence constituent de bons futurs scénarios de test.

Application pédagogique locale : pas d’authentification ni de durabilité au redémarrage, pas destinée à la production.
