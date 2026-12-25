# Complete VAPT, SonarQube & Pentest Guide (`oomnieye-helpdesk`)

This guide explains how your application repository (for **`https://oomnieye-helpdesk.labstackops.top`**) works together with your k3s **SonarQube** server (**`https://sonarscan.labstackops.top`**) to run full security scanning, automated pentesting, and downloadable reports—without modifying your running SonarQube server.

---

## 1. How It Works (End-to-End Flow)

```text
git push / Pull Request in your oomnieye-helpdesk repo
  │
  ├── 1. Gitleaks        ──► Scans code & git history for leaked secrets/API keys
  ├── 2. Trivy           ──► Scans dependencies (npm/pip/maven), Dockerfile & k8s YAML for CVEs
  ├── 3. SonarQube Scan  ──► Sends source code to https://sonarscan.labstackops.top (SAST + Quality Gate)
  ├── 4. CNES Report CLI ──► Reads SonarQube results & generates .docx / .xlsx / .md reports
  └── 5. OWASP ZAP       ──► Pentests live app https://oomnieye-helpdesk.labstackops.top & generates .html report
         │
         ▼
  GitHub Actions → Run Summary → "Artifacts" → Download `security-reports`
  (If Quality Gate or Critical/High CVEs fail → workflow fails & blocks merge/deploy)
```

---

## 2. What Each Tool Protects Against

| Tool | Type | Target | What It Catches | Output Report |
| :--- | :--- | :--- | :--- | :--- |
| **Gitleaks** | Secret Scan | App repo & git history | Hardcoded passwords, API keys, tokens | `gitleaks-report.sarif` |
| **Trivy** | SCA / IaC / Container | Packages, Dockerfile, k8s YAML | Known CVEs in libraries & misconfigs | `trivy-report.html` |
| **SonarQube** | SAST & Quality | Source code | OWASP Top 10, CWE bugs, security hotspots | SonarQube UI (`sonarscan.labstackops.top`) |
| **CNES Report CLI** | Reporting | SonarQube API | Exports SonarQube findings for sharing/audits | `.docx`, `.xlsx`, `.md`, `.csv` |
| **OWASP ZAP** | DAST / Pentest | `https://oomnieye-helpdesk.labstackops.top` | XSS, SQLi, missing security headers, CORS, TLS issues | `zap-pentest-report.html` |

---

## 3. Ready-to-Use Workflow for Your App Repo

Create `.github/workflows/security-vapt.yml` in your `oomnieye-helpdesk` repository.

### Required Secrets in `oomnieye-helpdesk`
Go to **Settings → Secrets and variables → Actions** in that repo and verify:
- `SONAR_TOKEN` — Token generated in SonarQube (`https://sonarscan.labstackops.top`)
- `SONAR_HOST_URL` — `https://sonarscan.labstackops.top`

### Workflow File (`.github/workflows/security-vapt.yml`)

```yaml
name: Security, VAPT & SonarQube Scan

on:
  push:
    branches:
      - main
  pull_request:
    types: [opened, synchronize, reopened]
  workflow_dispatch:

jobs:
  sast-and-vapt:
    name: SAST, Secrets, CVE & SonarQube Report
    runs-on: ubuntu-latest
    steps:
      - name: Checkout code
        uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - name: 1. Secret Scan (Gitleaks)
        uses: gitleaks/gitleaks-action@v2
        continue-on-error: true
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}

      - name: 2. Dependency & IaC Vulnerability Scan (Trivy)
        uses: aquasecurity/trivy-action@0.28.0
        with:
          scan-type: fs
          scan-ref: .
          severity: CRITICAL,HIGH
          format: template
          template: "@/contrib/html.tpl"
          output: reports/trivy-report.html
          exit-code: "0" # Change to "1" to block builds on CRITICAL/HIGH CVEs

      - name: 3. SonarQube Scan + Quality Gate
        uses: SonarSource/sonarqube-scan-action@v9
        env:
          SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
          SONAR_HOST_URL: ${{ secrets.SONAR_HOST_URL }}
        with:
          args: >
            -Dsonar.projectKey=${{ github.event.repository.name }}
            -Dsonar.qualitygate.wait=true

      - name: 4. Export SonarQube Report (CNES Report CLI)
        if: always()
        env:
          SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
          SONAR_HOST_URL: ${{ secrets.SONAR_HOST_URL }}
        run: |
          mkdir -p reports
          CNES_JAR=$(curl -s https://api.github.com/repos/cnescatlab/sonar-cnes-report/releases/latest \
            | grep -o 'https://[^"]*cnesreport[^"]*\.jar' | head -n1)
          curl -fsSL -o /tmp/cnesreport.jar "$CNES_JAR"
          java -jar /tmp/cnesreport.jar \
            -s "$SONAR_HOST_URL" \
            -t "$SONAR_TOKEN" \
            -p "${{ github.event.repository.name }}" \
            -o reports/

      - name: Upload SAST & VAPT Reports
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: sast-vapt-reports
          path: reports/

  dast-pentest:
    name: Live Pentest (OWASP ZAP)
    runs-on: ubuntu-latest
    needs: sast-and-vapt
    if: github.ref == 'refs/heads/main' || github.event_name == 'workflow_dispatch'
    steps:
      - name: 5. OWASP ZAP Baseline Pentest on Live App
        uses: zaproxy/action-baseline@v0.14.0
        with:
          target: "https://oomnieye-helpdesk.labstackops.top"
          cmd_options: "-a"
          fail_action: false # Change to true to fail pipeline on ZAP alerts
        continue-on-error: true

      - name: Upload Pentest Report
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: zap-pentest-report
          path: report_html.html
```

---

## 4. How to Download Your Reports
1. Open your **`oomnieye-helpdesk`** repository on GitHub.
2. Go to **Actions** → click the latest **Security, VAPT & SonarQube Scan** run.
3. Scroll down to **Artifacts**:
   - **`sast-vapt-reports`** → contains `trivy-report.html` + SonarQube `.docx` / `.xlsx` / `.md` / `.csv` reports.
   - **`zap-pentest-report`** → contains `report_html.html` (full OWASP ZAP pentest findings for `https://oomnieye-helpdesk.labstackops.top`).

---

## 5. How to Block Vulnerable Code Automatically
1. **SonarQube Quality Gate**: Kept active via `-Dsonar.qualitygate.wait=true`—if new vulnerabilities or unreviewed security hotspots are introduced, the job fails.
2. **Trivy Blocking**: Set `exit-code: "1"` in the Trivy step to fail the build whenever `CRITICAL` or `HIGH` CVEs exist.
3. **GitHub Branch Protection**: In `oomnieye-helpdesk` → **Settings → Branches**, protect `main` and require `SAST, Secrets, CVE & SonarQube Report` to pass before merging any Pull Request.
4. **Cloudflare Edge Protection**: Since `oomnieye-helpdesk.labstackops.top` is behind Cloudflare, enable **Cloudflare Managed WAF** and **Bot Fight Mode** in your Cloudflare dashboard to block exploit payloads at the edge.
