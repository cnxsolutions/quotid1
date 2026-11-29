#!/usr/bin/env bash
# Exécuté SUR le serveur par la CI (via SSH) : met le bot au commit demandé, le redémarre, vérifie qu'il tourne,
# et revient au commit précédent sinon.
# Usage : deploy.sh <sha> <dossier-du-projet> <service-systemd>
set -euo pipefail

sha="${1:?sha manquant}"
dir="${2:?dossier manquant}"
service="${3:?service manquant}"

[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "SHA invalide : $sha" >&2; exit 2; }
[[ "$service" =~ ^[A-Za-z0-9_.@-]+$ ]] || { echo "Nom de service invalide : $service" >&2; exit 2; }

cd "$dir"
previous="$(git rev-parse HEAD)"

install_and_restart() {
    .venv/bin/pip install --quiet -r requirements.txt
    # Une seule instance à la fois : le bot (polling Telegram) et son rappel mensuel en mémoire ne supportent pas la double exécution.
    sudo systemctl restart "$service"
    sleep 10
    systemctl is-active --quiet "$service"
}

git fetch --quiet origin
# .env et .venv sont ignorés par git : `reset --hard` ne les touche pas.
git reset --quiet --hard "$sha"

if install_and_restart; then
    echo "OK : $service tourne au commit ${sha:0:7}"
    exit 0
fi

echo "ÉCHEC : $service ne démarre pas au commit ${sha:0:7}. Retour à ${previous:0:7}." >&2
sudo journalctl -u "$service" -n 30 --no-pager >&2 || true
git reset --quiet --hard "$previous"
install_and_restart || echo "Le retour arrière a lui aussi échoué : intervention manuelle nécessaire." >&2
exit 1
