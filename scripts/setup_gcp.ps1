# Phase 0/2/4/5: one-time Google Cloud setup. Run in PowerShell from the project folder:
#   .\scripts\setup_gcp.ps1 -Project your-project-id
# Safe to run again; "already exists" messages are fine.
param(
  [Parameter(Mandatory = $true)][string]$Project,
  [string]$Region = "us-central1"
)
$ErrorActionPreference = "Continue"
$SA = "saathi-run@$Project.iam.gserviceaccount.com"

Write-Host "== Project" -ForegroundColor Cyan
gcloud config set project $Project

Write-Host "== Enabling APIs (takes 1-2 minutes)" -ForegroundColor Cyan
gcloud services enable aiplatform.googleapis.com run.googleapis.com cloudbuild.googleapis.com `
  artifactregistry.googleapis.com discoveryengine.googleapis.com storage.googleapis.com `
  pubsub.googleapis.com bigquery.googleapis.com secretmanager.googleapis.com logging.googleapis.com `
  documentai.googleapis.com

Write-Host "== Buckets: SOP documents and agent staging" -ForegroundColor Cyan
gcloud storage buckets create "gs://$Project-sops" --location=$Region
gcloud storage buckets create "gs://$Project-agent-staging" --location=$Region

Write-Host "== Pub/Sub topic for QA alerts" -ForegroundColor Cyan
gcloud pubsub topics create qa-alerts
gcloud pubsub subscriptions create qa-alerts-view --topic=qa-alerts

Write-Host "== BigQuery dataset and table for metrics" -ForegroundColor Cyan
bq --location=US mk --dataset "${Project}:saathi"
bq mk --table "${Project}:saathi.turns" "ts:TIMESTAMP,session_id:STRING,event:STRING,latency_ms:FLOAT,tool:STRING,ok:BOOLEAN,detail:STRING"

Write-Host "== Service account for Cloud Run" -ForegroundColor Cyan
gcloud iam service-accounts create saathi-run --display-name="SOP Saathi Cloud Run"
foreach ($role in @("roles/aiplatform.user", "roles/discoveryengine.viewer", "roles/pubsub.publisher",
                    "roles/bigquery.dataEditor", "roles/secretmanager.secretAccessor", "roles/logging.logWriter")) {
  gcloud projects add-iam-policy-binding $Project --member="serviceAccount:$SA" --role=$role --condition=None | Out-Null
  Write-Host "  granted $role"
}

Write-Host "== Let Cloud Build (default compute service account) build from source" -ForegroundColor Cyan
$num = gcloud projects describe $Project --format="value(projectNumber)"
$buildSA = "$num-compute@developer.gserviceaccount.com"
foreach ($role in @("roles/run.builder", "roles/storage.objectViewer")) {
  gcloud projects add-iam-policy-binding $Project --member="serviceAccount:$buildSA" --role=$role --condition=None | Out-Null
  Write-Host "  granted $role to $buildSA"
}

Write-Host "== Secrets from backend/.env (ERPNext keys, desk key)" -ForegroundColor Cyan
$envFile = Join-Path $PSScriptRoot "..\backend\.env"
if (Test-Path $envFile) {
  $vals = @{}
  Get-Content $envFile | Where-Object { $_ -match "^\s*([A-Z_]+)\s*=\s*(.+)$" } | ForEach-Object { $vals[$matches[1]] = $matches[2].Trim() }
  $map = @{ "ERPNEXT_API_KEY" = "erpnext-api-key"; "ERPNEXT_API_SECRET" = "erpnext-api-secret"; "DESK_API_KEY" = "desk-api-key" }
  foreach ($k in $map.Keys) {
    if ($vals[$k]) {
      $name = $map[$k]
      $tmp = New-TemporaryFile
      [IO.File]::WriteAllText($tmp, $vals[$k])
      gcloud secrets describe $name 2>$null | Out-Null
      if ($LASTEXITCODE -eq 0) { gcloud secrets versions add $name --data-file=$tmp } else { gcloud secrets create $name --data-file=$tmp }
      Remove-Item $tmp
      Write-Host "  stored $name"
    }
  }
} else { Write-Host "  backend/.env not found yet - rerun this script after Phase 3 to store secrets." }

Write-Host "`nDone. Next: upload SOP PDFs with" -ForegroundColor Green
Write-Host "  gcloud storage cp .\sop_pdfs\*.pdf gs://$Project-sops/"
