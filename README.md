# SONARQUBE-SCANNING

GitHub Actions pipeline to deploy **SonarQube** on **k3s** (via Helm) and optionally expose it through a **Cloudflare Tunnel**.

## Structure

- [`scripts/install-k3s-ubuntu.sh`](scripts/install-k3s-ubuntu.sh) — One-shot Ubuntu server setup script for k3s, Helm, sysctl tuning, and `KUBECONFIG_B64` output
- [`.github/workflows/deploy-sonarqube-k3s.yml`](.github/workflows/deploy-sonarqube-k3s.yml) — CI/CD pipeline to deploy or destroy SonarQube (and `cloudflared`) on k3s
- [`k8s/sonarqube-values.yaml`](k8s/sonarqube-values.yaml) — Helm values for SonarQube Community Build on k3s (`local-path` storage + `initSysctl`)
- [`k8s/cloudflared.yaml`](k8s/cloudflared.yaml) — Cloudflare Tunnel `cloudflared` Deployment

## 1. Install k3s on Ubuntu Server

Run on your Ubuntu server as root / with `sudo`:

```bash
curl -fsSL https://raw.githubusercontent.com/sainisoftravi/SONARQUBE-SCANNING/main/scripts/install-k3s-ubuntu.sh | sudo bash
```

Or clone the repo and run:

```bash
sudo bash scripts/install-k3s-ubuntu.sh
```

The script installs k3s + Helm, configures `vm.max_map_count=524288` for SonarQube, opens port `6443/tcp` if UFW is active, and prints the `KUBECONFIG_B64` value for GitHub Actions.

## Required GitHub Secrets

Add these in **Settings → Secrets and variables → Actions**:

| Secret | Required | Description |
| --- | --- | --- |
| `KUBECONFIG_B64` | Yes | Base64-encoded k3s kubeconfig (`base64 -w0 /etc/rancher/k3s/k3s.yaml`, with the server IP updated from `127.0.0.1` to your k3s node's reachable IP/host). |
| `SONARQUBE_MONITORING_PASSCODE` | Recommended | Passcode used by SonarQube liveness/readiness probes. |
| `CLOUDFLARE_TUNNEL_TOKEN` | Optional | Tunnel token from Cloudflare Zero Trust. When set, `cloudflared` is deployed automatically. |

## Cloudflare Tunnel Service URL

In your Cloudflare Zero Trust tunnel **Public Hostname** configuration, point your domain to:

```text
http://sonarqube-sonarqube.sonarqube.svc.cluster.local:9000
```

## Usage

1. Push to `main` (changes under `k8s/` or `.github/workflows/deploy-sonarqube-k3s.yml` trigger deployment automatically), **or**
2. Run **Actions → Deploy SonarQube on k3s → Run workflow** and choose `deploy` or `destroy`.
