# Vérifications de DataAudit 0.1.0

Essais du 23 décembre 2026 sous Linux. Les tests isolés exercent des réponses enregistrées ou simulées. Les mesures en ligne dépendent de l’heure de consultation, des quotas et du réseau utilisé.

## Vérifications reproductibles

| Vérification | Résultat |
| --- | --- |
| Python 3.11, 3.12 et 3.13 | 107 tests réussis sur chaque version |
| Bibliographie, résolution, extraction et classification | 12 cas synthétiques et 14 notices réelles annotées, complétés par des scénarios HTTP et CLI |
| Contrat JSON | Validation avec JSON Schema et relecture Pydantic |
| Rapport autonome | Recherche, filtres, dépliage et absence de débordement horizontal vérifiés dans Chromium aux largeurs de 390 et 1 280 pixels |
| Paquet wheel | Modèle HTML inclus et rendu du rapport d’exemple depuis le paquet installé |

Les réponses réelles consultées comprennent des fichiers déclarés par Zenodo, Dryad, PRIDE, GEO, ENA et BioStudies. Une requête vers Figshare a reçu un refus HTTP 403. Son cas positif et la récupération d’une archive Wayback ont été testés avec des réponses simulées. Les essais ne couvrent pas tous les dépôts, tous les navigateurs ni toutes les conditions de connexion.

## Mesure sur les 14 articles

La commande suivante permet de refaire la mesure. L’exemple diffusé conserve les résultats et les contrôles de cette exécution. Les longues déclarations sont abrégées et signalées dans les notes. Les extraits des articles et les identifiants sont fournis pour faciliter la vérification des résultats.

```bash
uv run dataaudit audit --bib examples/bibliographie.bib -c 3 --timeout 35 -f json -o nouvelle-mesure.json
```

| Résultat | Articles |
| --- | ---: |
| Disponibilité confirmée | 1 |
| Sur demande | 3 |
| Accès restreint | 2 |
| Sans déclaration repérée | 1 |
| À vérifier | 7 |
| **Total** | **14** |

Un des 14 articles a obtenu un signal de disponibilité positif pendant cette exécution. Parmi les sept résultats non résolus, trois relèvent d’un délai dépassé ou d’une erreur de service lors de l’accès à Europe PMC. Les autres comprennent un dépôt qui a répondu 503, un renvoi aux annexes, une page web sans fichier confirmé et des liens inaccessibles. Le taux de 7,1 % caractérise uniquement ce contrôle technique sur un petit ensemble choisi pour tester l’outil.

Les annotations de test sont indépendantes du rapport d’exemple. Elles utilisent des observations recueillies lors de plusieurs consultations. Par exemple, une notice dont le texte était temporairement inaccessible pendant l’audit a pu être annotée à partir d’un autre relevé. Les tests ne réécrivent jamais les résultats mesurés.

## DOI d’exemple

L’[article de Tedersoo et collègues](https://doi.org/10.1038/s41597-021-00981-0) est identifié par Crossref. Au moment des essais, ses assertions ne contenaient pas de déclaration exploitable. L’option `--crossref-only` a donc donné `not_stated`.

Le [texte intégral associé](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC8381906/fullTextXML) cite le [jeu de données déposé sur PlutoF](https://doi.org/10.15156/BIO/1359426) dans sa référence 50. La consultation du dépôt a renvoyé HTTP 503. Le statut obtenu est `unresolved`. Le lien peut fonctionner lors d’un prochain essai.
