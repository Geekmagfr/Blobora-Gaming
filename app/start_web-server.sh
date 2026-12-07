#!/bin/bash
# =============================================================================
# 🎮 start_web-server.sh : lancement de la ludothèque (macOS)
# -----------------------------------------------------------------------------
# Rôle : démarrer le serveur web local qui affiche la ludothèque.
#   La page lit le fichier gamelist.xml et le dossier media/ de chaque système
#   (organisation Recalbox : <système>/jeu.ext + gamelist.xml + media/).
#   Le scrap (création des gamelist.xml) se fait en dehors de ce script, avec
#   Recalbox ou un autre outil : voir app/pages/help.html.
#
#   1. 🔎 vérifie le dossier et compte les systèmes qui ont un gamelist.xml
#   2. 🌐 lance app/server.py et ouvre le navigateur (le mode démo se gère dans Paramètres)
#   Linux : fonctionne aussi (modifiez BIBLIO_PATH). Windows : python app\server.py
#
# Utilisation :
#   chmod +x app/start_web-server.sh   (une seule fois)
#   ./app/start_web-server.sh          démarre tout de suite, sans question :
#                                  accès cet ordinateur seulement, port 8000
#   ./app/start_web-server.sh -I       mode interactif : pose les questions
#                                  (lancer ou non, accès réseau, port)
#   ./app/start_web-server.sh -h       affiche cette aide
# =============================================================================


# ----------------------------------------------------------------------------
# 📁 Configuration
# ----------------------------------------------------------------------------
BIBLIO_PATH="/Volumes/Partage/Jeux Video/ludothèque/"   # racine : contient index.html, roms/ et app/
ROMS_DIR=""            # sous-dossier des systèmes ; vide = « roms » s'il existe, sinon la racine
DEFAULT_PORT=8000
BIND="127.0.0.1"       # 127.0.0.1 = cet ordinateur seulement ; 0.0.0.0 = réseau local (mode -I)
PORT="$DEFAULT_PORT"


# ----------------------------------------------------------------------------
# ⚙️  Paramètres
# ----------------------------------------------------------------------------
INTERACTIF=0
case "${1:-}" in
  "")      ;;
  -I)      INTERACTIF=1 ;;
  -h|--help)
    sed -n '/^# Utilisation/,/^# ====/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
    exit 0 ;;
  *)
    echo "❌ Paramètre inconnu : $1 (utilisez -I pour le mode interactif, -h pour l'aide)"
    exit 2 ;;
esac


# ----------------------------------------------------------------------------
# 🛠️  Fonctions utilitaires
# ----------------------------------------------------------------------------
titre() {
  echo
  echo "============================================================"
  echo "$1  $2"
  echo "============================================================"
}

# ask "Question ?" o|n   (2e argument = réponse par défaut) ; 0 = oui, 1 = non
ask() {
  local question="$1" default="${2:-n}" hint answer
  if [ "$default" = "o" ]; then hint="[O/n]"; else hint="[o/N]"; fi
  while true; do
    read -r -p "❓ $question $hint " answer || { echo; return 1; }
    answer=$(printf '%s' "$answer" | tr '[:upper:]' '[:lower:]')
    case "$answer" in
      "")            [ "$default" = "o" ] && return 0 || return 1 ;;
      o|oui|y|yes)   return 0 ;;
      n|non|no)      return 1 ;;
      *)             echo "   ↪ Répondez par o (oui) ou n (non)." ;;
    esac
  done
}


# ----------------------------------------------------------------------------
# 🚀 Préparation : python, dossier de travail, vérifications
# ----------------------------------------------------------------------------
titre "🎮" "Ludothèque"

PYTHON=$(command -v python3 || command -v python)
if [ -z "$PYTHON" ]; then
  echo "❌ Python est introuvable. Installez-le (https://www.python.org) puis relancez."
  exit 1
fi
echo "🐍 Python : $($PYTHON --version 2>&1)"

# Si BIBLIO_PATH n'existe pas (autre machine, Linux…), on utilise le dossier qui contient app/
if [ ! -d "$BIBLIO_PATH" ] && [ -f "$(dirname "${BASH_SOURCE[0]}")/server.py" ]; then
  BIBLIO_PATH="$( cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd )"
  echo "ℹ️  BIBLIO_PATH introuvable : on utilise $BIBLIO_PATH"
fi
cd "$BIBLIO_PATH" || {
  echo "❌ Dossier introuvable : $BIBLIO_PATH"
  echo "   💡 Le partage réseau est-il monté (Finder > Aller > Se connecter au serveur) ?"
  exit 1
}
echo "📁 Dossier de travail : $(pwd)"

for f in app/server.py app/demo.py app/demo-games.txt app/systemlist.xml app/systemlist.py app/recalbox.py app/systems-info.json app/gamelist_edit.py index.html app/pages/help.html app/version.json; do
  if [ ! -f "$f" ]; then
    echo "❌ Fichier manquant : $f (ce dossier est-il bien la racine de la ludothèque ?)"
    exit 1
  fi
done

# Dossier qui contient les systèmes
if [ -n "$ROMS_DIR" ]; then SCAN="$ROMS_DIR"
elif [ -d roms ]; then SCAN="roms"
else SCAN="."; fi

# 🔎 Comptage des systèmes scrappés
total=0; avec=0; sans=""
for d in "$SCAN"/*/; do
  [ -d "$d" ] || continue
  nom=$(basename "$d")
  case "$nom" in app|.*) continue ;; esac
  [ "$SCAN" = "." ] && [ ! -f "$d/gamelist.xml" ] && continue   # à la racine : on ignore les dossiers sans gamelist
  total=$((total+1))
  if [ -f "$d/gamelist.xml" ]; then avec=$((avec+1)); else sans="$sans $nom"; fi
done
echo "🔎 Systèmes avec gamelist.xml : $avec / $total (dossier : $SCAN)"
[ -n "$sans" ] && echo "⚠️  Pas encore scrappés :$sans"
[ "$avec" -eq 0 ] && echo "💡 Aucun gamelist.xml : faites d'abord le scrap (voir app/pages/help.html)."


# ----------------------------------------------------------------------------
# 🙋 Questions (uniquement avec -I)
# ----------------------------------------------------------------------------
questions() {
  local acces p
  echo
  ask "Lancer le serveur web ?" o || { echo "⏭️  Serveur non lancé."; echo "🏁 Terminé. 👋"; exit 0; }

  while true; do
    echo
    echo "   Qui peut accéder à la page ?"
    echo "   1) 🔒 Cet ordinateur seulement (127.0.0.1)         recommandé"
    echo "   2) 📡 Tout le réseau local (0.0.0.0)"
    read -r -p "👉 Votre choix [1] : " acces || { echo; exit 0; }
    case "${acces:-1}" in
      1) BIND="127.0.0.1"; break ;;
      2) BIND="0.0.0.0"
         echo "⚠️  Les fiches, images et vidéos seront lisibles depuis le réseau (les ROM ne sont jamais servies)."
         ask "Confirmer l'accès réseau ?" n && break ;;
      *) echo "   ↪ Choix invalide." ;;
    esac
  done

  while true; do
    read -r -p "🔌 Port [$DEFAULT_PORT] : " p || { echo; exit 0; }
    p="${p:-$DEFAULT_PORT}"
    case "$p" in
      *[!0-9]*|"") echo "   ↪ Le port doit être un nombre." ;;
      *) PORT="$p"; break ;;
    esac
  done
}

[ "$INTERACTIF" -eq 1 ] && questions


# ----------------------------------------------------------------------------
# 🌐 Serveur web local (app/server.py)
# ----------------------------------------------------------------------------
echo
echo "🌍 Ludothèque : http://localhost:$PORT"
if [ "$BIND" != "127.0.0.1" ]; then
  ip=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || hostname -I 2>/dev/null | cut -d" " -f1)
  [ -n "$ip" ] && echo "📡 Depuis le réseau local : http://$ip:$PORT"
fi
echo "🛑 Ctrl+C pour arrêter le serveur."

# Ouvrir le navigateur une seconde après le démarrage du serveur
if command -v open >/dev/null 2>&1 && [ "$(uname)" = "Darwin" ]; then
  ( sleep 1; open "http://localhost:$PORT" ) &
elif command -v xdg-open >/dev/null 2>&1; then      # Linux
  ( sleep 1; xdg-open "http://localhost:$PORT" ) &
fi

trap 'echo; echo "🛑 Serveur arrêté."; echo "👋 À bientôt !"; exit 0' INT

ARGS=(--port "$PORT" --bind "$BIND")
[ -n "$ROMS_DIR" ] && ARGS+=(--roms-dir "$ROMS_DIR")
"$PYTHON" app/server.py "${ARGS[@]}"
