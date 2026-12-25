#!/usr/bin/env bash
set -euo pipefail

# Complete setup script to prepare an Ubuntu server with k3s, Helm,
# and kernel settings required by SonarQube.
#
# Usage:
#   sudo bash scripts/install-k3s-ubuntu.sh
# Optional env vars:
#   SERVER_IP=<public-or-reachable-ip>   (auto-detected if omitted)
#   K3S_VERSION=<version>                (defaults to latest stable)

if [ "${EUID}" -ne 0 ]; then
  echo "Please run as root (e.g., sudo bash $0)"
  exit 1
fi

echo "==> [1/6] Installing prerequisites..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y curl ca-certificates

echo "==> [2/6] Configuring kernel parameters for SonarQube/Elasticsearch..."
cat <<'EOF' >/etc/sysctl.d/99-sonarqube.conf
vm.max_map_count=524288
fs.file-max=131072
EOF
sysctl --system >/dev/null

echo "==> [3/6] Detecting server IP for k3s TLS SAN..."
if [ -z "${SERVER_IP:-}" ]; then
  SERVER_IP="$(curl -4 -sf --max-time 5 https://ifconfig.me || true)"
fi
if [ -z "${SERVER_IP:-}" ]; then
  SERVER_IP="$(hostname -I | awk '{print $1}')"
fi
echo "Using SERVER_IP=${SERVER_IP}"

echo "==> [4/6] Installing k3s..."
INSTALL_K3S_EXEC="server --tls-san ${SERVER_IP} --write-kubeconfig-mode 644"
export INSTALL_K3S_EXEC
if [ -n "${K3S_VERSION:-}" ]; then
  export INSTALL_K3S_VERSION="${K3S_VERSION}"
fi
curl -sfL https://get.k3s.io | sh -

echo "==> Waiting for k3s node to be Ready..."
until k3s kubectl get nodes >/dev/null 2>&1; do
  sleep 2
done
k3s kubectl wait --for=condition=Ready node --all --timeout=180s

echo "==> [5/6] Configuring kubeconfig and installing Helm..."
TARGET_USER="${SUDO_USER:-root}"
TARGET_HOME="$(getent passwd "${TARGET_USER}" | cut -d: -f6)"
mkdir -p "${TARGET_HOME}/.kube"
cp /etc/rancher/k3s/k3s.yaml "${TARGET_HOME}/.kube/config"
chown -R "${TARGET_USER}:${TARGET_USER}" "${TARGET_HOME}/.kube"
chmod 600 "${TARGET_HOME}/.kube/config"

if ! command -v helm >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
fi

echo "==> [6/6] Checking UFW firewall (if active)..."
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow 6443/tcp >/dev/null
  echo "Opened port 6443/tcp in UFW for remote kubectl / GitHub Actions."
fi

echo ""
echo "============================================================"
echo " k3s is installed and ready!"
echo "============================================================"
k3s kubectl get nodes
echo ""
echo "KUBECONFIG_B64 for GitHub Actions secret (server: https://${SERVER_IP}:6443):"
sed "s|127.0.0.1|${SERVER_IP}|g" /etc/rancher/k3s/k3s.yaml | base64 -w0
echo ""
echo "============================================================"
