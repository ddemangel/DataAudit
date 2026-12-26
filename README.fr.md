# DataAudit

[English](README.md) · [Exemple JSON](examples/audit-14.json) · [Schéma](docs/schema.json) · [Contribution](CONTRIBUTING.md) · [Licence MIT](LICENSE)

DataAudit lit des DOI d’articles ou une bibliographie BibTeX, recherche les déclarations de disponibilité et vérifie les ressources citées. Le rapport distingue un fichier repéré, une notice de dépôt, un accès contrôlé, une erreur temporaire et un lien mort.

## Action GitHub

Pour contrôler une bibliographie et télécharger un rapport HTML consultable hors ligne, placez votre bibliographie publique `refs.bib` à la racine du dépôt. Enregistrez le fichier suivant dans `.github/workflows/dataaudit.yml`. Lancez-le depuis **Actions → Research data availability → Run workflow**.

```yaml
name: Research data availability
on: workflow_dispatch
permissions:
  contents: read

jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: ddemangel/DataAudit@v0.1.3
        with:
          bib: refs.bib
          format: html
          out: report.html
          timeout: '30'
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7
        with:
          name: data-availability
          path: report.html
          if-no-files-found: error
          retention-days: 7
```

Pour un seul article, remplacez `bib: refs.bib` par `doi: '10.1038/s41597-021-00981-0'`. Vous pouvez combiner les deux entrées. Séparez plusieurs DOI par des espaces ou des retours à la ligne. Les doublons sont éliminés.

| Entrée | Rôle | Valeur par défaut |
| --- | --- | --- |
| `doi` | DOI d’articles ou liens DOI | Fournir `doi`, `bib` ou les deux |
| `bib` | Chemin du fichier BibTeX UTF-8 dans le dépôt | Facultatif avec `doi` |
| `format` | `terminal`, `json` ou `html` | `terminal` |
| `out` | Destination du rapport | Journal pour le terminal, sinon `report.json` ou `report.html` |
| `timeout` | Secondes par requête HTTP | `15` |

Une exécution réussie signifie que l’audit a abouti. Téléchargez l’artefact **data-availability** pour voir les résultats, y compris les cas à vérifier. Ce workflow contacte des services externes et conserve le rapport pendant sept jours. Utilisez des entrées publiques et consultez les [précautions de confidentialité](SECURITY.md) avant de le partager.

## Démarrage

Utiliser Python 3.11 ou plus récent et [uv](https://docs.astral.sh/uv/). Après décompression ou clonage, ouvrir un terminal dans le dossier contenant `pyproject.toml`. Le projet est déjà initialisé. La première installation nécessite un accès aux paquets Python.

```bash
uvx --from . dataaudit version
uvx --from . dataaudit audit 10.1038/s41597-021-00981-0
uvx --from . dataaudit audit --bib refs.bib -f json -o out.json
uvx --from . dataaudit render out.json -o rapport.html
uvx --from . dataaudit schema -o docs/schema.json
```

Sur macOS, `open rapport.html` ouvre le rapport dans le navigateur. Les filtres, la recherche et les sections dépliables fonctionnent hors ligne. Cliquer sur un DOI ou sur une source ouvre une page externe.

### Essai reproductible sans interroger les dépôts

Une fois les dépendances installées, ces commandes relisent l’exemple inclus et affichent les mêmes résultats à chaque exécution.

```bash
uv sync --locked
uv run --offline dataaudit render examples/audit-14.json -f terminal
uv run --offline dataaudit render examples/audit-14.json -o rapport.html
```

![Répartition sur 14 articles. Une disponibilité confirmée, trois sur demande, deux accès restreints, une déclaration non repérée et sept cas à vérifier.](docs/example.svg)

Les résultats illustrent un audit particulier sur une sélection de 14 articles. Le [compte rendu](docs/validation.md) explique pourquoi plusieurs contrôles sont restés sans conclusion.

Pour effectuer une **nouvelle mesure** sur les 14 articles, utiliser le BibTeX fourni. L’audit en direct dépend des services distants et peut prendre plusieurs minutes.

```bash
uv run dataaudit audit -b examples/bibliographie.bib -c 3 --timeout 35 -f json -o mesure.json
uv run dataaudit render mesure.json -f html -o mesure.html
```

### Installation classique avec pip

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
dataaudit version
dataaudit audit --bib refs.bib -f html -o rapport.html
```

Sous Windows PowerShell, activer l’environnement avec `.venv\Scripts\Activate.ps1`. Le paquet installé est aussi exécutable avec `python -m dataaudit`. Si le fichier wheel est disponible, `python -m pip install dataaudit_cli-0.1.3-py3-none-any.whl` installe la même application.

## Commandes

| Commande ou option | Effet |
| --- | --- |
| `audit DOI...` | Accepte plusieurs DOI, préfixes `doi:` et adresses `doi.org`. Normalise la casse et retire les doublons en conservant l’ordre. |
| `audit -b chemin.bib` | Combine les arguments et les champs `doi` du BibTeX UTF-8. Utilise aussi un champ `url` pointant vers doi.org en l’absence de DOI. |
| `-f terminal`, `-f json`, `-f html` | Sélectionne la sortie. Le terminal est le choix initial. |
| `-o chemin` | Crée les répertoires parents. Sans chemin, les exports utilisent `report.json` ou `report.html`. Une sortie existante est remplacée. |
| `-c 8` | Jusqu’à 8 articles en cours par défaut. Plage de 1 à 64. Les requêtes Crossref sont espacées. |
| `--timeout 10` | Délai en secondes par requête, redirections comprises. Pour les textes volumineux, essayer 30 à 40 secondes. |
| `--crossref-only` | Limite la recherche des déclarations à Crossref. Les ressources d’une déclaration trouvée restent vérifiées. |
| `--wayback` | Après un GET 404 ou 410 sur une URL sans paramètres, interroge la Wayback Machine et sonde le fichier archivé. Désactivé par défaut. |
| `render fichier.json` | Valide le rapport avec Pydantic et recalcule les agrégats à partir des statuts enregistrés, sans requête réseau. Sortie HTML par défaut. |
| `schema [-o chemin]` | Exporte le JSON Schema issu des modèles Pydantic. Le champ `schema_version` du rapport vaut `"0.1"`. |
| `version` | Affiche `dataaudit 0.1.3`. |

Les entrées BibTeX sans DOI sont signalées puis ignorées. Un DOI fourni mais mal formé provoque une erreur d’entrée. Un DOI bien formé dont la résolution échoue reste présent dans le rapport. Le code de sortie vaut 0 pour un rapport produit, 1 si aucun DOI n’est disponible et 2 pour une erreur d’utilisation. Un rapport peut contenir des cas non résolus avec un code de sortie 0.

## Sources et vérifications

1. Un appel [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) par DOI normalisé fournit les métadonnées et les assertions. `DATAAUDIT_MAILTO` est facultatif. Seul Crossref reçoit ce paramètre si l’utilisateur le renseigne.
2. À défaut de déclaration exploitable, [Europe PMC](https://europepmc.org/RestfulWebService) est interrogé par DOI exact. Le lecteur JATS examine les rubriques de disponibilité, puis « Data Records » en l’absence de déclaration pertinente. Il suit les renvois vers des citations typées comme jeux de données. Europe PMC bénéficie d’une seconde tentative après certaines erreurs temporaires.
3. Les identifiants reconnus sont dédupliqués. L’article lui-même est exclu des DOI de données. Les noms de dépôts, les méthodes, les signaux, les statuts HTTP et les éventuels messages sont conservés dans le JSON.
4. Une URL ordinaire ou un DOI sans API dédiée passe par une requête HEAD puis une sonde GET limitée à 8 192 octets utiles. Une réponse HTML ou une redirection seule ne suffit pas. Le client ferme le flux après l’échantillon. Certaines réponses peuvent être plus volumineuses au niveau du transport.
5. Le rapport HTML est autonome. Il présente les résultats par statut et par année de publication. Les graphiques comparent des groupes d’articles observés lors du même audit. Ils ne mesurent pas l’évolution d’un même jeu de données dans le temps.

| Dépôt | Signal technique recherché |
| --- | --- |
| [Zenodo](https://developers.zenodo.org/) | Identifiant de version ou de concept correspondant, accès ouvert et fichiers répertoriés. |
| [Figshare](https://docs.figshare.com/) | Notice d’article publique et fichiers avec URL de téléchargement, version prise en compte. Les DOI de collections passent par la sonde générique. |
| [Dryad](https://datadryad.org/api/v2) | DOI correspondant, notice publique publiée, taille positive et lien de téléchargement. |
| [GEO](https://www.ncbi.nlm.nih.gov/geo/) | Accession GSE, GSM ou GDS publique avec fichier complémentaire indiqué par GEO. |
| [ENA](https://www.ebi.ac.uk/ena/portal/api/) | Accession SRA ou BioProject, dont SRR et PRJNA, avec au moins un fichier indiqué pour une exécution. |
| [PRIDE](https://www.ebi.ac.uk/pride/ws/archive/) | Accession PXD associée à un emplacement de fichier public. |
| [BioStudies](https://www.ebi.ac.uk/biostudies/) | Étude E-MTAB ou E-GEOD correspondante avec chemin de fichier référencé. |

## Interpréter le rapport

| Statut | Sens |
| --- | --- |
| `available` | Au moins un fichier signalé comme public par le dépôt, ou début de fichier reçu. |
| `archived` | Aucun accès direct confirmé et un début de fichier récupéré dans une capture Wayback. |
| `restricted` | Restriction explicite dans le texte ou l’API du dépôt, ou ressource nécessitant une authentification ou bloquée juridiquement. |
| `on_request` | Données proposées sur demande, sans accès direct confirmé ni restriction explicite prioritaire. |
| `dead_link` | Tous les identifiants retenus ont été contrôlés par GET et ont renvoyé 404 ou 410. |
| `not_stated` | Article identifié, aucune déclaration repérée dans les sources consultables. Le texte peut exister ailleurs. |
| `unresolved` | Indices insuffisants, texte inexploitable, page de présentation, quota, refus 403, erreur de service ou délai dépassé. |

**Taux de disponibilité** = (`available` + `archived`) / nombre total d’articles uniques. Les cas non résolus restent au dénominateur. Les articles non datés ne figurent pas dans les groupes par année. Le statut résume l’article entier. Une ressource positive suffit même si d’autres vérifications échouent. Lire `checks` pour connaître chaque observation.

### Limites et confidentialité

- Les heuristiques couvrent surtout les déclarations en anglais, avec quelques formulations en français. Une annexe sans identifiant, un intitulé inhabituel ou une page nécessitant JavaScript peuvent échapper au contrôle.
- Un dépôt peut signaler un fichier devenu inaccessible. La sonde ne contrôle ni l’intégrité du fichier complet, ni la licence, ni le contenu scientifique, ni la reproductibilité de l’étude. Les archives peuvent être plus anciennes que la publication.
- Le programme consulte des services externes et les liens publics extraits. Les rapports peuvent contenir des URL, les extraits des déclarations et le chemin du BibTeX. Vérifier ces champs avant diffusion. L’option Wayback communique les URL concernées à Internet Archive.
- Les adresses locales littérales, ports non standard et URL avec authentifiants sont refusés. Sans proxy, le programme vérifie les adresses DNS avant chaque requête. Si un proxy est configuré, la résolution lui est déléguée. Pour un déploiement partagé, limiter également le réseau sortant au niveau de l’infrastructure.

## Tests et création du paquet

```bash
uv sync --locked --extra dev
uv run --locked --extra dev pytest -q
uv run --locked --extra dev ruff check .
uv run --locked --extra dev ruff format --check .
uv build --wheel
```

Les tests s’exécutent sans dépendre des sites distants. Les 12 cas synthétiques se trouvent dans `tests/fixtures/classification.json`. Les 14 cas réels de `tests/fixtures/real_articles.json` comprennent le DOI, l’identifiant PMC, la source, un extrait normalisé si disponible, les contrôles retenus et le motif du statut attendu. Les extraits sont volontairement courts. Les cas sont choisis pour tester les règles et ne constituent pas un échantillon représentatif.

Les détails de l’essai en ligne figurent dans [le compte rendu](docs/validation.md). Le [schéma JSON](docs/schema.json) est généré par la commande `schema`. La licence MIT couvre le code. Les publications citées restent sous leurs licences respectives.
