# Phase 5: deploy SOP Saathi (React app + backend) to Cloud Run. Run from the project folder:
#   .\scripts\deploy.ps1 -Project your-project-id
#   .\scripts\deploy.ps1 -Project your-project-id -Region europe-west4   (closer to India; Gemini runs there too)
# Reads settings from backend/.env; secrets come from Secret Manager (setup_gcp.ps1 stores them).
param(
  [Parameter(Mandatory = $true)][string]$Project,
  [string]$Region = "us-central1",
  [int]$MinInstances = 1   # 1 = no cold start during judging; set 0 after the hackathon to save credits
)
$secretKeys = @("ERPNEXT_API_KEY", "ERPNEXT_API_SECRET", "DESK_API_KEY", "LOCAL_DB_PATH", "STATIC_DIR")
$envFile = Join-Path $PSScriptRoot "..\backend\.env"
$pairs = @()
Get-Content $envFile | Where-Object { $_ -match "^\s*([A-Z_]+)\s*=\s*(.+)$" } | ForEach-Object {
  if ($secretKeys -notcontains $matches[1]) { $pairs += "$($matches[1])=$($matches[2].Trim())" }
}
# Gemini Live native audio is offered in these regions; run Gemini next to the service when possible
$liveRegions = @("us-central1","us-east1","us-east4","us-east5","us-south1","us-west1","us-west4",
                 "europe-central2","europe-north1","europe-southwest1","europe-west1","europe-west4","europe-west8")
if ($liveRegions -contains $Region) {
  $pairs = @($pairs | Where-Object { $_ -notmatch "^GOOGLE_CLOUD_LOCATION=" }) + "GOOGLE_CLOUD_LOCATION=$Region"
}
$envVars = ($pairs -join "@")
$secrets = @()
foreach ($s in @(@("ERPNEXT_API_KEY", "erpnext-api-key"), @("ERPNEXT_API_SECRET", "erpnext-api-secret"), @("DESK_API_KEY", "desk-api-key"))) {
  gcloud secrets describe $s[1] --project $Project 2>$null | Out-Null
  if ($LASTEXITCODE -eq 0) { $secrets += "$($s[0])=$($s[1]):latest" }
}

$cmd = @("run", "deploy", "sop-saathi", "--source", ".", "--project", $Project, "--region", $Region,
  "--service-account", "saathi-run@$Project.iam.gserviceaccount.com", "--allow-unauthenticated",
  "--timeout", "3600", "--session-affinity", "--min-instances", "$MinInstances", "--memory", "1Gi",
  "--set-env-vars", "^@^$envVars")
if ($secrets.Count) { $cmd += @("--set-secrets", ($secrets -join ",")) }
Write-Host "gcloud $($cmd -join ' ')" -ForegroundColor DarkGray
& gcloud @cmd
