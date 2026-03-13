# TkImage Studio

**TkImage Studio** est un outil de bureau Python pour la gestion, l'annotation et le
prétraitement d'images destiné aux projets de Machine Learning.

## Fonctionnalités v3.0

| Catégorie | Fonctionnalité |
|-----------|----------------|
| **Chargement** | Ouvrir une image unique ou un dossier entier en session |
| **Visualisation** | Visionneuse avec zoom, panoramique, barre de miniatures |
| **Filtres** | Niveaux de gris, flou, netteté, contraste, luminosité, inversion, autocontraste, égalisation, débruitage, contours, embossage, postérisation, solarisation |
| **Segmentation** | Seuillage, masque binaire, extraction de ROI |
| **Géométrie** | Recadrage interactif, rotation (angle libre), redimensionnement, compression JPEG |
| **Visualisation 3D** | Surface d'intensité, carte de profondeur, pile de tranches |
| **Annotations** | Description, notes, étiquettes, coordonnées de zone — export JSON/CSV — statuts accept/reject/flag, historique |
| **Review Queue** | File de révision scrollable avec badges de statut et actions mass |
| **Review Studio** | Vue 3 panneaux : file de révision + aperçu image + scores qualité + actions |
| **Classification** | Assignation de classe par image, statistiques par classe |
| **IA SAM** | Segmentation automatique SAM (Segment Anything Model) (optionnel) |
| **IA GDINO** | Détection par texte GroundingDINO (optionnel) |
| **Optical Flow** | Interpolation d'annotations entre frames clés (optionnel, cv2) |
| **Qualité** | Analyse automatique : netteté, luminosité, contraste, bruit, score composite |
| **Dataset Health** | Tableau de bord matplotlib : distribution des classes, histogramme qualité, équilibre des splits |
| **Splits** | Découpage stratifié ou aléatoire train/val/test avec export YOLO |
| **Export** | COCO JSON, YOLO TXT, Pascal VOC XML, CSV, HuggingFace Dataset, TFRecord |
| **MLOps** | HuggingFace Hub push, DVC intégration, MLflow tracking (optionnel) |
| **Pipeline Studio** | Éditeur de pipelines : ajouter/réordonner/configurer des étapes, sauvegarder en JSON |
| **Exécution Pipeline** | Dialog de lancement avec barre de progression et log en direct |
| **TaskQueue** | File de tâches asynchrones avec indicateur de progression |
| **Logs** | Viewer de logs avec filtrage par niveau et rafraîchissement auto |
| **IA Panel** | Panneau d'assistance (OpenAI/Mistral/Anthropic/custom) en appel asynchrone |
| **Undo/Redo** | Pile de 20 états |
| **Raccourcis clavier** | Ctrl+O/Z/S/Y, Flèches, +/-, F, Suppr |

---

## Prérequis

- Python **3.10** ou supérieur
- pip

---

## Installation

```bash
# Cloner ou décompresser le projet
cd tkimage_studio

# Créer un environnement virtuel (recommandé)
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS

# Installer les dépendances de base
pip install -r requirements.txt
```

### Dépendances optionnelles

Les modules suivants sont automatiquement désactivés si absents — aucune erreur au démarrage.

```bash
# Segmentation SAM
pip install torch torchvision segment-anything

# Détection GroundingDINO
pip install groundingdino-py

# Optical Flow (interpolation d'annotations)
pip install opencv-python

# Similarité sémantique CLIP
pip install git+https://github.com/openai/CLIP.git

# Export HuggingFace Dataset
pip install datasets

# Export TFRecord
pip install tensorflow

# MLflow tracking
pip install mlflow

# DVC intégration
pip install dvc

# HuggingFace Hub push
pip install huggingface_hub
```

---

## Lancement

```bash
cd tkimage_studio
python main.py
```

---

## Structure du projet

```
tkimage_studio/
├── main.py                        # Point d'entrée
├── README.md
├── requirements.txt
├── assets/
│   ├── icons/                     # Icônes de l'application (optionnel)
│   └── themes/                    # Thèmes visuels (optionnel)
├── data/
│   ├── input_images/              # Images source
│   ├── output_images/             # Images exportées
│   ├── annotations/               # session.json (auto-persisté)
│   ├── labels/                    # session_labels.json (auto-persisté)
│   ├── exports/                   # Export COCO/YOLO/VOC/CSV/HF/TFRecord
│   ├── splits/                    # Splits train/val/test JSON
│   ├── pipelines/                 # Pipelines JSON (Pipeline Studio)
│   └── cache/                     # Cache + rapports qualité
├── models/
│   ├── api_config.json            # Configuration de l'API IA
│   ├── sam/                       # Checkpoints SAM (optionnel)
│   ├── gdino/                     # Checkpoints GroundingDINO (optionnel)
│   └── clip/                      # Cache modèle CLIP (optionnel)
├── tests/
│   ├── test_transform_sync.py     # 39 tests unitaires CoordinateTransformer
│   └── test_phase6_integration.py # Tests d'intégration Phase 4-5
└── src/
    ├── ui/
    │   ├── main_window.py         # Fenêtre racine + câblage callbacks
    │   ├── menu_bar.py            # Barre de menus (Fichier/Filtres/Outils/…)
    │   ├── left_toolbar.py        # Barre d'outils verticale
    │   ├── image_viewer.py        # Canevas zoom/pan/recadrage + miniatures
    │   ├── right_panel.py         # Panneau IA asynchrone
    │   ├── status_panel.py        # Barre de statut inférieure
    │   ├── review_queue_panel.py  # File de révision d'annotations
    │   ├── dataset_health_dashboard.py  # Tableau de bord qualité dataset
    │   ├── pipeline_builder.py    # Éditeur de pipelines (Pipeline Studio)
    │   ├── pipeline_run_dialog.py # Dialog d'exécution de pipeline
    │   └── review_studio.py       # Studio de révision 3 panneaux
    ├── core/
    │   ├── file_manager.py        # Dialogues fichiers, save, export
    │   ├── image_loader.py        # Session + cache LRU des miniatures
    │   ├── image_processor.py     # Tous les filtres et transformations
    │   ├── annotation_manager.py  # Annotations + statuts + historique
    │   ├── classification_manager.py  # Labels par image + persistence
    │   ├── stats_manager.py       # Statistiques image et session
    │   ├── transform_sync.py      # CoordinateTransformer (9 transforms)
    │   ├── task_queue.py          # TaskQueue asynchrone + ProgressOverlay
    │   ├── logger.py              # setup_logging + LogViewerDialog
    │   ├── sam_engine.py          # Wrapper SAM lazy-load
    │   ├── gdino_engine.py        # Wrapper GroundingDINO lazy-load
    │   ├── optical_flow.py        # OpticalFlowInterpolator (LK + fallback)
    │   ├── quality_analyzer.py    # QualityAnalyzer + QualityReport
    │   ├── clip_engine.py         # CLIPEngine similarité sémantique
    │   ├── split_manager.py       # SplitManager train/val/test stratifié
    │   ├── export_engine.py       # ExportEngine 6 formats
    │   ├── mlops_integrations.py  # HFHub + DVC + MLflow
    │   ├── pipeline_data_model.py # Pipeline + PipelineStep + PipelineLibrary
    │   └── pipeline_executor.py   # PipelineExecutor (7 types d'étapes)
    └── utils/
        ├── constants.py           # Constantes globales + chemins
        ├── config_manager.py      # ConfigManager + HF token obfuscation
        ├── helpers.py             # Fonctions utilitaires pures
        └── validators.py          # Validation des entrées
```

---

## Menu Outils (v3.0)

Le menu **Outils** donne accès à toutes les fonctionnalités avancées :

| Sous-menu | Action |
|-----------|--------|
| Exporter le dataset | COCO JSON / YOLO TXT / Pascal VOC XML / CSV / HuggingFace / TFRecord |
| File de révision… | ReviewQueuePanel — validation annotation par annotation |
| Santé du dataset… | DatasetHealthDashboard — graphiques qualité et splits |
| Pipeline Studio… | PipelineBuilder — éditeur de pipelines complet |
| Exécuter un pipeline… | PipelineRunDialog — progression en direct |
| Review Studio… | ReviewStudio — vue combinée révision + qualité |

---

## Pipeline Studio

Le **Pipeline Studio** permet de créer des pipelines de traitement réutilisables composés d'étapes chainées :

| Type d'étape | Description |
|-------------|-------------|
| `filter` | Appliquer un filtre PIL (ex: `apply_grayscale`) |
| `sam_segment` | Segmentation automatique SAM sur les bbox existantes |
| `gdino_detect` | Détection par prompt texte GroundingDINO |
| `optical_flow` | Interpolation d'annotations entre frames-clés |
| `quality_check` | Analyse qualité + flag des images low-quality |
| `export` | Export du dataset dans le format choisi |
| `custom` | Appel d'un callable Python arbitraire |

Les pipelines sont sauvegardés en JSON dans `data/pipelines/`.

---

## Raccourcis clavier

| Raccourci | Action |
|-----------|--------|
| `Ctrl+O` | Ouvrir une image |
| `Ctrl+Shift+O` | Ouvrir un dossier |
| `Ctrl+S` | Enregistrer |
| `Ctrl+Z` | Annuler |
| `Ctrl+Y` | Rétablir |
| `←` / `→` | Image précédente / suivante |
| `+` / `-` | Zoom avant / arrière |
| `F` | Ajuster à la fenêtre |
| `Suppr` | Supprimer de la session |

---

## Configuration de l'API IA

Modifiez `models/api_config.json` ou utilisez le panneau IA (bouton ⚙ dans la barre d'outils) :

```json
{
  "provider": "openai",
  "api_url": "https://api.openai.com/v1/chat/completions",
  "model": "gpt-4o",
  "max_tokens": 1024,
  "api_key": "sk-..."
}
```

La clé API est masquée dans l'interface et n'est jamais affichée dans la console.
Le token Hugging Face est stocké obfusqué dans la configuration (XOR + base64).

---

## Dépendances de base

| Package | Rôle |
|---------|------|
| `Pillow` | Chargement, traitement et sauvegarde d'images |
| `numpy` | Calculs statistiques des canaux |
| `matplotlib` | Visualisation 3D et tableaux de bord qualité |
| `requests` | Appels à l'API IA |

---

## Formats d'images supportés

`.jpg` `.jpeg` `.png` `.bmp` `.gif` `.tiff` `.tif` `.webp` `.ico` `.ppm` `.pgm`


---

## Prérequis

- Python **3.10** ou supérieur
- pip

---

## Installation

```bash
# Cloner ou décompresser le projet
cd tkimage_studio

# Créer un environnement virtuel (recommandé)
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS

# Installer les dépendances
pip install -r requirements.txt
```

---

## Lancement

```bash
cd tkimage_studio
python main.py
```

---

## Structure du projet

```
tkimage_studio/
├── main.py                        # Point d'entrée
├── README.md
├── requirements.txt
├── assets/
│   ├── icons/                     # Icônes de l'application (optionnel)
│   └── themes/                    # Thèmes visuels (optionnel)
├── data/
│   ├── input_images/              # Images source
│   ├── output_images/             # Images exportées
│   ├── annotations/               # session.json (auto-persisté)
│   ├── labels/                    # session_labels.json (auto-persisté)
│   └── cache/                     # Cache temporaire
├── models/
│   └── api_config.json            # Configuration de l'API IA
└── src/
    ├── ui/
    │   ├── main_window.py         # Fenêtre racine + câblage callbacks
    │   ├── menu_bar.py            # Barre de menus
    │   ├── left_toolbar.py        # Barre d'outils verticale avec tooltips
    │   ├── image_viewer.py        # Canevas zoom/pan/recadrage + miniatures
    │   ├── right_panel.py         # Panneau IA asynchrone
    │   └── status_panel.py        # Barre de statut inférieure
    ├── core/
    │   ├── file_manager.py        # Dialogues fichiers, save, export
    │   ├── image_loader.py        # Session + cache LRU des miniatures
    │   ├── image_processor.py     # Tous les filtres et transformations
    │   ├── annotation_manager.py  # Annotations par image + persistence
    │   ├── classification_manager.py  # Labels par image + persistence
    │   └── stats_manager.py       # Statistiques image et session
    └── utils/
        ├── constants.py           # Constantes globales
        ├── helpers.py             # Fonctions utilitaires pures
        └── validators.py          # Validation des entrées
```

---

## Raccourcis clavier

| Raccourci | Action |
|-----------|--------|
| `Ctrl+O` | Ouvrir une image |
| `Ctrl+Shift+O` | Ouvrir un dossier |
| `Ctrl+S` | Enregistrer |
| `Ctrl+Z` | Annuler |
| `Ctrl+Y` | Rétablir |
| `←` / `→` | Image précédente / suivante |
| `+` / `-` | Zoom avant / arrière |
| `F` | Ajuster à la fenêtre |
| `Suppr` | Supprimer de la session |

---

## Configuration de l'API IA

Modifiez `models/api_config.json` ou utilisez le panneau IA (bouton ⚙ dans la barre d'outils) :

```json
{
  "provider": "openai",
  "api_url": "https://api.openai.com/v1/chat/completions",
  "model": "gpt-4o",
  "max_tokens": 1024,
  "api_key": "sk-..."
}
```

La clé API est masquée dans l'interface et n'est jamais affichée dans la console.

---

## Dépendances

| Package | Rôle |
|---------|------|
| `Pillow` | Chargement, traitement et sauvegarde d'images |
| `numpy` | Calculs statistiques des canaux |
| `matplotlib` | Visualisation 3D (surface, carte d'intensité) |
| `requests` | Appels à l'API IA |

---

## Formats d'images supportés

`.jpg` `.jpeg` `.png` `.bmp` `.gif` `.tiff` `.tif` `.webp` `.ico` `.ppm` `.pgm`
