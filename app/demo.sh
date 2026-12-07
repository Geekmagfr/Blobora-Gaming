#!/bin/bash
# =============================================================================
# 🧪 demo.sh : crée la ludothèque de démonstration (macOS, Linux)
# -----------------------------------------------------------------------------
# Rôle : fabriquer ROM-DEMO/ à la racine de la ludothèque, sans toucher à roms/ :
#   1. un dossier par système de app/systemlist.xml ;
#   2. des fichiers factices (nom + extension d'un jeu) d'après app/demo-games.txt,
#      pour qu'un logiciel de scrap croie que les jeux sont présents.
# Le vrai travail est fait par app/demo.py (le même code que le bouton « Lancer la démo »
# de l'interface web). Sous Windows, lancez directement :  python app\demo.py
#
# Utilisation :
#   ./app/demo.sh            crée la démo (peut être relancé sans risque)
#   ./app/demo.sh --remove   supprime ROM-DEMO/ (seulement s'il a été créé par ce script)
#   ./app/demo.sh --games autre-liste.txt
# =============================================================================

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
PYTHON=$(command -v python3 || command -v python)
if [ -z "$PYTHON" ]; then
  echo "❌ Python est introuvable. Installez-le (https://www.python.org) puis relancez." >&2
  exit 1
fi
echo "🧪 Démo de la ludothèque"
exec "$PYTHON" "$DIR/demo.py" "$@"
