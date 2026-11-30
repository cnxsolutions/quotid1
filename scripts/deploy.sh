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
    # `set -e` est ignoré dans une fonction appelée par `if` : chaque échec doit renvoyer 1 explicitement.
    .venv/bin/pip install --quiet -r requirements.txt || return 1
    # Une seule instance à la fois : le bot (polling Telegram) et son rappel mensuel en mémoire ne supportent pas la double exécution.
    sudo systemctl restart "$service" || return 1
    sleep 15
    # Avec Restart=always, un bot qui plante est relancé : « actif » ne suffit pas, il ne doit avoir redémarré aucune fois.
    systemctl is-active --quiet "$service" || return 1
    [ "$(systemctl show -p NRestarts --value "$service")" = "0" ]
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
