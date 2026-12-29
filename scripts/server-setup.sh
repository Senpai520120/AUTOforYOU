#!/usr/bin/env bash
# server-setup.sh - optional helper for a clean VPS (Ubuntu 22.04/24.04, Debian 12), task 7.5.
# Run once as root:   sudo ./scripts/server-setup.sh
# Idempotent: a repeated run breaks nothing and does not create a second swap. Every action is printed.
# The same steps by hand are described in DEPLOY_NOTES.md (section "Manual server preparation").
#
# Variables (optional):
#   DEPLOY_USER    user for deploys (default deploy)
#   SSH_PORT       extra SSH port for ufw (ports are taken from `sshd -T`, fallback 22)
#   SWAP_SIZE_GB   swap file size if no swap yet (default 2)   # TO CHECK by measurement (4 GB RAM)
#   SWAP_SWAPPINESS value of vm.swappiness (default 10)                # TO CHECK by measurement under load
# The script has no architecture-dependent paths: the architecture is taken from dpkg (amd64/arm64).
set -euo pipefail

DEPLOY_USER="${DEPLOY_USER:-deploy}"
SSH_PORT="${SSH_PORT:-}"
SWAP_SIZE_GB="${SWAP_SIZE_GB:-2}"
SWAP_SWAPPINESS="${SWAP_SWAPPINESS:-10}"
# Paths can be replaced (tests in a sandbox); on the server the defaults are used.
SWAP_FILE="${SWAP_FILE:-/swapfile}"
FSTAB_FILE="${FSTAB_FILE:-/etc/fstab}"
SYSCTL_FILE="${SYSCTL_FILE:-/etc/sysctl.d/99-autoforyou.conf}"

step() { echo "[server-setup] $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run as root (sudo ./scripts/server-setup.sh)."
[[ "$SWAP_SIZE_GB" =~ ^[1-9][0-9]*$ ]] || die "SWAP_SIZE_GB must be an integer > 0 (now '$SWAP_SIZE_GB')."
[[ "$DEPLOY_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || die "DEPLOY_USER contains invalid characters."

export DEBIAN_FRONTEND=noninteractive

# ─── 1. Packages and Docker from the official repository ─────────────────────
if [ "${SERVER_SETUP_SKIP_APT:-0}" = 1 ]; then
    step "packages and Docker: skipped (SERVER_SETUP_SKIP_APT=1)"
else
    step "apt: base packages (ca-certificates, curl, gnupg, git, ufw, unattended-upgrades)"
    apt-get update -qq
    apt-get install -y -qq ca-certificates curl gnupg git ufw unattended-upgrades

    if command -v docker > /dev/null 2>&1 && docker compose version > /dev/null 2>&1; then
        step "Docker and Compose v2 are already installed - skipping"
    else
        # shellcheck disable=SC1091
        . /etc/os-release
        case "${ID:-}" in ubuntu | debian) ;; *) die "Ubuntu and Debian are supported (now '${ID:-?}')." ;; esac
        codename="${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}"
        [ -n "$codename" ] || die "could not determine the release codename from /etc/os-release."
        step "Docker: key and repository download.docker.com ($ID $codename, architecture $(dpkg --print-architecture))"
        install -m 0755 -d /etc/apt/keyrings
        curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
        chmod a+r /etc/apt/keyrings/docker.asc
        echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$ID $codename stable" \
            > /etc/apt/sources.list.d/docker.list
        step "Docker: installing docker-ce, compose-plugin, buildx-plugin"
        apt-get update -qq
        apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
        systemctl enable --now docker
    fi
fi

# ─── 2. User for deploys ─────────────────────────────────────────────────────
if id "$DEPLOY_USER" > /dev/null 2>&1; then
    step "user $DEPLOY_USER already exists"
else
    step "creating user $DEPLOY_USER (no password, key-only login)"
    useradd --create-home --shell /bin/bash "$DEPLOY_USER"
fi
step "adding $DEPLOY_USER to the docker group (access to Docker = near-root rights, give it only to trusted users)"
usermod -aG docker "$DEPLOY_USER"

# ─── 3. Firewall ─────────────────────────────────────────────────────────────
# Docker opens published ports itself, bypassing ufw. Compose publishes only nginx (80/443) outside;
# the DB listens on 127.0.0.1. Do not publish other ports without need.
# SSH ports are taken from the running sshd config (there may be several), so we do not lock ourselves out.
SSH_PORTS=()
while IFS= read -r port; do
    [ -n "$port" ] && SSH_PORTS+=("$port")
done < <(sshd -T 2> /dev/null | awk '/^port /{print $2}' | sort -un || true)
[ -n "$SSH_PORT" ] && SSH_PORTS+=("$SSH_PORT")
[ "${#SSH_PORTS[@]}" -gt 0 ] || SSH_PORTS=(22)
for port in "${SSH_PORTS[@]}"; do
    { [[ "$port" =~ ^[0-9]+$ ]] && [ "$port" -ge 1 ] && [ "$port" -le 65535 ]; } || die "SSH port '$port' is out of range 1-65535."
done
step "ufw: allowing SSH ports ${SSH_PORTS[*]}, 80/tcp, 443/tcp; everything else inbound is closed"
ufw default deny incoming > /dev/null
ufw default allow outgoing > /dev/null
for port in "${SSH_PORTS[@]}"; do
    ufw allow "$port/tcp" > /dev/null
done
ufw allow 80/tcp > /dev/null
ufw allow 443/tcp > /dev/null
ufw --force enable > /dev/null

# ─── 4. Automatic security updates ───────────────────────────────────────────
step "unattended-upgrades: enabling daily security updates"
if [ "${SERVER_SETUP_SKIP_APT:-0}" != 1 ]; then
    cat > /etc/apt/apt.conf.d/20auto-upgrades <<'APT'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT
fi

# ─── 5. Swap and vm.swappiness ───────────────────────────────────────────────
if [ -n "$(swapon --show 2> /dev/null)" ]; then
    step "swap is already configured ($(swapon --show --noheadings 2> /dev/null | head -n 1)) - leaving it alone"
else
    step "no swap found: creating $SWAP_FILE of ${SWAP_SIZE_GB} GB"
    fallocate -l "${SWAP_SIZE_GB}G" "$SWAP_FILE" || dd if=/dev/zero of="$SWAP_FILE" bs=1M count=$((SWAP_SIZE_GB * 1024)) status=none
    chmod 600 "$SWAP_FILE"
    mkswap "$SWAP_FILE" > /dev/null
    swapon "$SWAP_FILE"
    if ! grep -qs "^${SWAP_FILE}[[:space:]]" "$FSTAB_FILE"; then
        echo "$SWAP_FILE none swap sw 0 0" >> "$FSTAB_FILE"
        step "added to $FSTAB_FILE (swap survives a reboot)"
    fi
fi
step "vm.swappiness=$SWAP_SWAPPINESS -> $SYSCTL_FILE"
mkdir -p "$(dirname "$SYSCTL_FILE")"
printf '# Written by scripts/server-setup.sh (task 7.5). Low value: swap only as a safety net against OOM.\nvm.swappiness=%s\n' "$SWAP_SWAPPINESS" > "$SYSCTL_FILE"
sysctl -w "vm.swappiness=$SWAP_SWAPPINESS" > /dev/null

# ─── Summary ─────────────────────────────────────────────────────────────────
step "done. Next:"
step "  1) add the public SSH key to ~$DEPLOY_USER/.ssh/authorized_keys (chmod 700 .ssh, 600 authorized_keys)"
step "  2) log in as $DEPLOY_USER: git clone <repository>, cp .env.example .env, fill in .env"
step "  3) ./deploy.sh --build ; then ./scripts/init-letsencrypt.sh (if TLS_MODE=letsencrypt)"
step "  Disable password login and root in /etc/ssh/sshd_config only after checking key login (the script does not change SSH)."
