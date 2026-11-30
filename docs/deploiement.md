# Déploiement en production (Oracle Cloud, systemd)

Un merge sur `main` lance la CI puis, si elle est verte, le job `deploy` : SSH vers le serveur, `scripts/deploy.sh`
(mise au commit, `pip install`, `systemctl restart`, vérification, retour arrière si le service ne démarre pas).

**Les migrations SQL restent manuelles** : à jouer dans Supabase AVANT de merger la PR qui en dépend.

## 1. Sur le serveur (une seule fois)

Prérequis : Python 3.10 ou plus (3.12 recommandé), git, un clone du dépôt, un `.env` rempli.

```bash
sudo git clone https://github.com/cnxsolutions/quotid1.git /opt/quotid1   # ou le dossier déjà utilisé
sudo chown -R <utilisateur> /opt/quotid1 && cd /opt/quotid1
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env                                         # secrets : jamais dans Git
```

Service `/etc/systemd/system/quotid1.service` (adapter si le tien existe déjà) :

```ini
[Unit]
Description=Quotid1 (bot Telegram)
After=network-online.target
Wants=network-online.target

[Service]
User=<utilisateur>
WorkingDirectory=/opt/quotid1
ExecStart=/opt/quotid1/.venv/bin/python main.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now quotid1
```

Droits restreints pour le déploiement (`sudo visudo -f /etc/sudoers.d/quotid1-deploy`) :

```
<utilisateur> ALL=(root) NOPASSWD: /usr/bin/systemctl restart quotid1, /usr/bin/journalctl -u quotid1 -n 30 --no-pager
```

Ne modifie jamais un fichier suivi par Git sur le serveur : le déploiement fait `git reset --hard`.
`.env` et `.venv` sont ignorés par Git, donc intacts.

**Un seul bot à la fois** : si l'ancien bot tourne ailleurs (autre service, `screen`, ton Mac), arrête-le, sinon
Telegram renvoie une erreur de conflit et le rappel mensuel part en double.

## 2. Réseau Oracle

Le port 22 doit être joignable depuis GitHub Actions. Les adresses des runners changent : ouvre le 22 dans la
« Security List » du VCN (et le pare-feu de la machine) pour ce service, et garde l'authentification par clé uniquement
(`PasswordAuthentication no`).

## 3. Clé de déploiement (sur ton ordinateur, pas dans le chat)

```bash
ssh-keygen -t ed25519 -N "" -C "quotid1-deploy" -f ./quotid1_deploy
ssh-copy-id -i ./quotid1_deploy.pub <utilisateur>@<ip-du-serveur>   # ou ajoute la clé publique à authorized_keys
ssh-keyscan -t ed25519 <ip-du-serveur> > ./known_hosts_quotid1
```

## 4. Secrets GitHub (environnement `production`)

```bash
gh api -X PUT repos/cnxsolutions/quotid1/environments/production        # crée l'environnement
gh secret set SSH_HOST        --env production --repo cnxsolutions/quotid1 --body "<ip-du-serveur>"
gh secret set SSH_USER        --env production --repo cnxsolutions/quotid1 --body "<utilisateur>"
gh secret set SSH_KEY         --env production --repo cnxsolutions/quotid1 < ./quotid1_deploy
gh secret set SSH_KNOWN_HOSTS --env production --repo cnxsolutions/quotid1 < ./known_hosts_quotid1
# Seulement si différents des valeurs par défaut (/opt/quotid1 et quotid1) :
gh variable set DEPLOY_PATH    --env production --repo cnxsolutions/quotid1 --body "/chemin/du/projet"
gh variable set DEPLOY_SERVICE --env production --repo cnxsolutions/quotid1 --body "nom-du-service"
rm ./quotid1_deploy ./quotid1_deploy.pub ./known_hosts_quotid1                  # la clé privée ne reste nulle part
```

Option : GitHub → Settings → Environments → `production` → *Required reviewers* pour valider chaque déploiement.

## 5. Retour arrière

Automatique si le service ne démarre pas (le job échoue et le serveur revient au commit précédent). Pour revenir
manuellement : `git revert` du commit fautif sur une branche, PR, merge.

## 6. Migrations SQL à jouer (dans l'ordre, dans Supabase > SQL Editor)

Toutes sont **additives et idempotentes** : on peut les jouer d'un coup avant d'activer le déploiement automatique,
et les rejouer sans risque. Le code mergé sur `main` suppose qu'elles sont jouées : **ne configure les secrets de
déploiement qu'après les avoir toutes jouées**.

| Lot | Fichier |
|---|---|
| L1 | `migrations/2026_11_categories_types_comptes.sql` |
| L2 | `migrations/2026_11_reglages_investissement.sql` |
| L4 | `migrations/2026_11_plan_mensuel.sql` (remplace `record_checkpoint`) |
| L6 | `migrations/2026_11_investissements_pro.sql` |

## 7. Lancer un déploiement à la main

```bash
gh workflow run CI --ref main        # lance les contrôles puis le déploiement sur main
gh run watch                         # suivre le déroulement
```
Le déploiement ne s'exécute que sur `main`. Il vérifie que le service est actif ET qu'il n'a redémarré aucune fois
pendant 15 secondes (le service est en `Restart=always` : un bot qui plante serait relancé et paraîtrait « actif »).
