# SONARQUBE-SCANNING

GitHub Actions pipeline to deploy **SonarQube** on **k3s** (via Helm) and optionally expose it through a **Cloudflare Tunnel**.

## Structure

- [`scripts/install-k3s-ubuntu.sh`](scripts/install-k3s-ubuntu.sh) — One-shot Ubuntu server setup script for k3s, Helm, sysctl tuning, and `KUBECONFIG_B64` output
- [`.github/workflows/deploy-sonarqube-k3s.yml`](.github/workflows/deploy-sonarqube-k3s.yml) — CI/CD pipeline to deploy or destroy SonarQube (and `cloudflared`) on k3s
- [`.github/workflows/deploy-zap-ui-k3s.yml`](.github/workflows/deploy-zap-ui-k3s.yml) — CI/CD pipeline to deploy the browser-based **OWASP ZAP Web Scanner** (`NodePort 30901`) on k3s
- [`zap-ui/`](zap-ui/) — FastAPI + HTML UI to enter any URL in the browser, run ZAP scans, and view/download HTML & JSON reports
- [`k8s/zap-scanner.yaml`](k8s/zap-scanner.yaml) — Kubernetes Deployment & NodePort (`30901`) Service for ZAP daemon + Web UI
- [`.github/workflows/sonarqube-scan.yml`](.github/workflows/sonarqube-scan.yml) — Reusable GitHub Actions workflow (`workflow_call`) for scanning your other repositories
- [`.github/workflows/security-vapt-scan.yml`](.github/workflows/security-vapt-scan.yml) — Reusable VAPT + Pentest + Report workflow (Gitleaks, Trivy, SonarQube, CNES Report, OWASP ZAP)
- [`examples/caller-sonarqube-scan.yml`](examples/caller-sonarqube-scan.yml) — Example workflow for SonarQube-only scan
- [`examples/caller-security-vapt.yml`](examples/caller-security-vapt.yml) — Example workflow for full VAPT + Pentest + Reports
- [`examples/sonar-project.properties`](examples/sonar-project.properties) — Optional `sonar-project.properties` template
- [`docs/COMPLETE-SETUP-AND-USAGE-GUIDE.md`](docs/COMPLETE-SETUP-AND-USAGE-GUIDE.md) — Complete end-to-end guide (k3s + SonarQube + Cloudflare Tunnel + VAPT + Reports + App onboarding)
- [`docs/VAPT-SCAN-GUIDE.md`](docs/VAPT-SCAN-GUIDE.md) — Complete VAPT, OWASP ZAP Pentest, Trivy, Gitleaks & SonarQube Report guide (`my-app`)
- [`docs/HOW-TO-DOWNLOAD-REPORTS.md`](docs/HOW-TO-DOWNLOAD-REPORTS.md) — Step-by-step guide to generating and downloading `.docx`, `.xlsx`, and `.html` reports
- [`k8s/sonarqube-values.yaml`](k8s/sonarqube-values.yaml) — Helm values for SonarQube Community Build on k3s (`local-path` storage + `initSysctl`)
- [`k8s/hpa.yaml`](k8s/hpa.yaml) — HorizontalPodAutoscaler (`autoscaling/v2`) for SonarQube and `cloudflared`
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
| `KUBECONFIG_B64` | Optional (on `self-hosted`) | Only needed if the runner does not already have `~/.kube/config` or readable `/etc/rancher/k3s/k3s.yaml`. |
| `SONARQUBE_MONITORING_PASSCODE` | Recommended | Passcode used by SonarQube liveness/readiness probes (defaults to `change-me-monitoring-passcode` if omitted). |
| `CLOUDFLARE_TUNNEL_TOKEN` | Optional | Not needed when `cloudflared` runs via `systemd` on the host. |

## Cloudflare Tunnel Service URL

Since `cloudflared` is running via `systemd` on the Ubuntu server (outside k3s), `CLOUDFLARE_TUNNEL_TOKEN` is **not** needed in GitHub Secrets.

In your Cloudflare Zero Trust tunnel **Public Hostname** configuration, point your domain (`https://sonar.xyz.com`) to:

```text
http://localhost:30900
```

## Usage

1. Push to `main` (changes under `k8s/` or `.github/workflows/deploy-sonarqube-k3s.yml` trigger deployment automatically), **or**
2. Run **Actions → Deploy SonarQube on k3s → Run workflow** and choose `deploy` or `destroy`.

## 4. Connect GitHub Repos & Scan Your Programs

1. Open your SonarQube URL (through Cloudflare Tunnel) and log in.
2. Connect GitHub in SonarQube:
   - Go to **Administration → Configuration → General Settings → DevOps Platform Integrations → GitHub** (or **Projects → Create Project → From GitHub**).
   - Provide your GitHub App / Personal Access Token so SonarQube can access your repositories.
3. In each program repository you want to scan:
   - Add two repository secrets (**Settings → Secrets and variables → Actions**):
     - `SONAR_TOKEN`: Token generated in SonarQube (**My Account → Security → Generate Tokens** or project onboarding)
     - `SONAR_HOST_URL`: Your public Cloudflare Tunnel URL (e.g. `https://sonar.yourdomain.com`)
   - Copy [`examples/caller-sonarqube-scan.yml`](examples/caller-sonarqube-scan.yml) to `.github/workflows/sonarqube.yml` in that repo.
