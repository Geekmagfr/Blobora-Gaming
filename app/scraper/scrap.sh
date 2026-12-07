#!/bin/bash
# =============================================================================
# 🖼️  scrap.sh : lance le scraper (macOS, Linux)
# -----------------------------------------------------------------------------
# Rôle : récupérer jaquettes, descriptions et infos des jeux (ScreenScraper, IGDB,
# traduction) et écrire les gamelist.xml. Le vrai travail est fait par scraper.py.
# Sous Windows : app\scraper\scrap.bat  (ou la page Paramètres > Scrap de l'interface).
#
# Utilisation :
#   chmod +x app/scraper/scrap.sh      (une seule fois)
#   ./app/scraper/scrap.sh                         tous les systèmes du dossier roms
#   ./app/scraper/scrap.sh --roms ROM-DEMO         la ludothèque de démo
#   ./app/scraper/scrap.sh --systems switch2 nes   certains systèmes
#   ./app/scraper/scrap.sh --help                  toutes les options
# =============================================================================

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
PYTHON=$(command -v python3 || command -v python)
if [ -z "$PYTHON" ]; then
  echo "❌ Python est introuvable. Installez-le (https://www.python.org) puis relancez." >&2
  exit 1
fi
if ! "$PYTHON" -c "import requests" 2>/dev/null; then
  echo "❌ Le module « requests » est absent. Installez-le :  $PYTHON -m pip install requests" >&2
  echo "   (si pip répond « externally-managed-environment » : ajoutez --user --break-system-packages)" >&2
  exit 1
fi
cd "$DIR/../.." || exit 1          # racine de la ludothèque : les chemins relatifs (--roms ROM-DEMO) s'y appliquent
echo "🖼️  Scrap de la ludothèque"
exec "$PYTHON" "$DIR/scraper.py" "$@"
