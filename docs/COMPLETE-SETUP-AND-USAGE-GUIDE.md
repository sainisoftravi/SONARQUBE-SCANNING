# Complete Guide: SonarQube on k3s + Cloudflare Tunnel + VAPT + Reports

This is the complete end-to-end guide covering how **k3s**, **SonarQube**, **Cloudflare Tunnel**, **VAPT / OWASP ZAP scanning**, and **report downloads** connect together—and the exact steps to add this to any new or already-running application repository.

*(All examples use `https://sonar.xyz.com` for SonarQube, `https://app.xyz.com` for your live app, and `my-app` as the repository/project name.)*

---

## 1. Architecture Overview

```text
  [ Ubuntu Server (k3s + systemd cloudflared) ]
    ├── k3s namespace: sonarqube
    │     ├── sonarqube-postgres   (PostgreSQL 16 + 10Gi local-path PVC)
    │     ├── sonarqube-sonarqube  (SonarQube 26.12.0.136340 + 20Gi PVC, NodePort 30900)
    │     └── sonarqube-hpa        (HorizontalPodAutoscaler)
    └── systemd: cloudflared
          └── Routes https://sonar.xyz.com ──► http://localhost:30900

  [ Any Application Repo (e.g. my-app) ]
    └── GitHub Actions (.github/workflows/security-vapt.yml)
          ├── 1. Gitleaks        ──► Secret/credential leak scan
          ├── 2. Trivy           ──► Dependency, Dockerfile & k8s CVE scan (trivy-report.html)
          ├── 3. SonarQube Scan  ──► Sends code to https://sonar.xyz.com (SAST + Quality Gate)
          ├── 4. CNES Report CLI ──► Exports SonarQube results (.docx / .xlsx / .md / .csv)
          └── 5. OWASP ZAP       ──► Pentests https://app.xyz.com (report_html.html)
                │
                ▼
          GitHub Actions → Artifacts → Download ZIP reports
```

---

## Part 1 — One-Time Server & SonarQube Setup

### Step 1: Install k3s on Your Ubuntu Server
Run on your Ubuntu server:
```bash
curl -fsSL https://raw.githubusercontent.com/sainisoftravi/SONARQUBE-SCANNING/main/scripts/install-k3s-ubuntu.sh | sudo bash
```

### Step 2: Configure Cloudflare Tunnel (`systemd`)
In Cloudflare Zero Trust → **Tunnels → Published application**:
- **Hostname**: `sonar.xyz.com`
- **Service URL**:
  ```text
  http://localhost:30900
  ```

### Step 3: Deploy SonarQube via GitHub Actions
1. Register your self-hosted runner (or add `KUBECONFIG_B64` secret in `SONARQUBE-SCANNING`).
2. Run **Actions → Deploy SonarQube on k3s → Run workflow** (`action: deploy`).
3. Open `https://sonar.xyz.com`:
   - Initial login: `admin` / `admin` (set a new password).
   - Go to **Administration → Configuration → General Settings → General → Server base URL** and set it to `https://sonar.xyz.com`.

---

## Part 2 — Connect Any Application Repo (Step-by-Step)

Repeat these 3 steps for **every** application repository you want to scan.

### Step 1: Create Project & Token in SonarQube
1. Open `https://sonar.xyz.com` → **Projects → Create Project → Create a local project**.
2. Set **Project Key** to match your repo name (e.g., `my-app`).
3. Generate a token (**My Account → Security → Generate Tokens**) and copy it.

### Step 2: Add 2 Secrets to Your App Repository
In your app repo on GitHub → **Settings → Secrets and variables → Actions → New repository secret**:
- `SONAR_TOKEN` = `<your SonarQube token>`
- `SONAR_HOST_URL` = `https://sonar.xyz.com`

### Step 3: Add Scanning to Your App Workflow

Choose **Option A** (separate workflow file) or **Option B** (add directly into your existing build/deploy workflow).

#### Option A — Standalone Workflow File
Create `.github/workflows/security-vapt.yml` in `my-app`:

```yaml
name: Security, VAPT & SonarQube Scan

on:
  push:
    branches: [main]
  pull_request:
    types: [opened, synchronize, reopened]
  workflow_dispatch:

jobs:
  security-vapt:
    uses: sainisoftravi/SONARQUBE-SCANNING/.github/workflows/security-vapt-scan.yml@main
    with:
      project_key: "my-app"
      target_url: "https://app.xyz.com" # Leave "" if app is not deployed yet
      fail_on_cve: false
      fail_on_quality_gate: true
    secrets:
      SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
      SONAR_HOST_URL: ${{ secrets.SONAR_HOST_URL }}
```

#### Option B — Add Inside an Already-Running Build/Deploy Workflow
If `my-app` already has a `.github/workflows/deploy.yml` with a `build-and-deploy` job, add the `security-vapt` job and make `deploy` depend on it (`needs: security-vapt`):

```yaml
jobs:
  security-vapt:
    uses: sainisoftravi/SONARQUBE-SCANNING/.github/workflows/security-vapt-scan.yml@main
    with:
      project_key: "my-app"
      target_url: "https://app.xyz.com"
      fail_on_cve: true          # Blocks deploy if CRITICAL/HIGH CVEs are found
      fail_on_quality_gate: true # Blocks deploy if SonarQube Quality Gate fails
    secrets:
      SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
      SONAR_HOST_URL: ${{ secrets.SONAR_HOST_URL }}

  deploy:
    needs: security-vapt         # Runs ONLY if security-vapt passes
    runs-on: ubuntu-latest
    steps:
      - name: Deploy application
        run: echo "Deploying verified application..."
```

---

## Part 3 — How VAPT, Scanning & Reports Work

When you push code or open a Pull Request in `my-app`, the reusable workflow ([`.github/workflows/security-vapt-scan.yml`](../.github/workflows/security-vapt-scan.yml)) runs 5 checks automatically:

1. **Gitleaks**: Scans source code and git history for leaked API keys, tokens, and passwords.
2. **Trivy**: Scans dependencies (`package.json`, `requirements.txt`, `pom.xml`, etc.), Dockerfiles, and Kubernetes manifests for `CRITICAL`/`HIGH` CVEs and generates `trivy-report.html`.
3. **SonarQube Scan**: Sends source code to `https://sonar.xyz.com` for SAST (OWASP Top 10, CWE vulnerabilities, bugs, code smells) and checks the **Quality Gate**.
4. **CNES Report CLI**: Connects to `https://sonar.xyz.com` using `SONAR_TOKEN` and exports `.docx`, `.xlsx`, `.md`, and `.csv` reports.
5. **OWASP ZAP** *(runs when `target_url` is set)*: Runs an automated baseline pentest against `https://app.xyz.com` (XSS, SQLi, missing security headers, CORS, TLS) and generates `report_html.html`.

---

## Part 4 — How to Download Reports & Protect Production

### Downloading Reports
> Do **not** look for a download button in the SonarQube UI (`https://sonar.xyz.com`)—Community Build does not include PDF export.

1. Open your **app repo** (`my-app`) on GitHub → **Actions** tab.
2. Click the latest workflow run.
3. Scroll down to **Artifacts**:
   - **`sast-vapt-reports`** (ZIP): contains `trivy-report.html` + SonarQube `.docx`, `.xlsx`, `.md`, `.csv` reports.
   - **`zap-pentest-report`** (ZIP): contains `report_html.html` (OWASP ZAP pentest report).

### Protecting Your Applications
1. Set `fail_on_quality_gate: true` and `fail_on_cve: true` in your caller workflow.
2. Enable **GitHub Branch Protection** on `main` and require `security-vapt` checks to pass before merging PRs.
3. Keep **Cloudflare Managed WAF** enabled in front of `https://app.xyz.com`.
