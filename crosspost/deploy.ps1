#Requires -Version 7.2
<#
.SYNOPSIS
  Prints (and with -Apply, runs) the gcloud commands for the Dev.to cross-post Cloud Run job.
.DESCRIPTION
  Without -Apply nothing is executed and nothing is written: the commands are only printed.
  This script never takes or prints a secret value. Safe to re-run: a resource that already
  exists is skipped. With -Apply it stops before the job deploy until the secret has a key:
    gcloud secrets versions add devto-api-key --data-file=-   (paste, then Ctrl+D or Ctrl+Z Enter)
.EXAMPLE
  ./crosspost/deploy.ps1 -Project my-project -Region us-central1 -AlertEmail me@example.com
#>
param(
  [Parameter(Mandatory = $true)][string]$Project,
  [Parameter(Mandatory = $true)][string]$Region,
  [string]$AlertEmail = '<ALERT_EMAIL>',
  [string]$Since = '2026-12-23T00:00:00',
  [switch]$Live,
  [switch]$Apply
)

$ErrorActionPreference = 'Stop'

if ($Apply -and $AlertEmail -eq '<ALERT_EMAIL>') {
  throw 'Pass -AlertEmail when using -Apply.'
}

$Job       = 'devto-crosspost'
$JobSa     = "$Job-run"
$InvokerSa = "$Job-invoker"
$JobSaEmail     = "$JobSa@$Project.iam.gserviceaccount.com"
$InvokerSaEmail = "$InvokerSa@$Project.iam.gserviceaccount.com"
$Bucket    = "$Project-crosspost-ledger"
$Secret    = 'devto-api-key'
$Repo      = 'crosspost'
$Image     = "$Region-docker.pkg.dev/$Project/$Repo/$Job`:latest"
$LiveFlag  = if ($Live) { '1' } else { '0' }
$PolicyFile = Join-Path ([System.IO.Path]::GetTempPath()) "$Job-alert-policy.json"

$Policy = @"
{
  "displayName": "$Job failed run",
  "combiner": "OR",
  "conditions": [{
    "displayName": "Cloud Run job execution failed",
    "conditionThreshold": {
      "filter": "metric.type=\"run.googleapis.com/job/completed_execution_count\" AND resource.type=\"cloud_run_job\" AND resource.label.job_name=\"$Job\" AND metric.label.result=\"failed\"",
      "comparison": "COMPARISON_GT",
      "thresholdValue": 0,
      "duration": "0s",
      "aggregations": [{ "alignmentPeriod": "900s", "perSeriesAligner": "ALIGN_SUM" }]
    }
  }]
}
"@

$Commands = @(
  @{ Note = 'Enable the APIs';
     Cmd  = "gcloud services enable run.googleapis.com cloudscheduler.googleapis.com secretmanager.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com monitoring.googleapis.com --project $Project" },
  @{ Note = 'Service account for the job'; Check = "gcloud iam service-accounts describe $JobSaEmail --project $Project";
     Cmd  = "gcloud iam service-accounts create $JobSa --display-name `"$Job job`" --project $Project" },
  @{ Note = 'Service account that only triggers the job'; Check = "gcloud iam service-accounts describe $InvokerSaEmail --project $Project";
     Cmd  = "gcloud iam service-accounts create $InvokerSa --display-name `"$Job scheduler`" --project $Project" },
  @{ Note = 'Bucket for the ledger'; Check = "gcloud storage buckets describe gs://$Bucket --project $Project";
     Cmd  = "gcloud storage buckets create gs://$Bucket --project $Project --location $Region --uniform-bucket-level-access" },
  @{ Note = 'Job may read/write objects in that bucket only';
     Cmd  = "gcloud storage buckets add-iam-policy-binding gs://$Bucket --member serviceAccount:$JobSaEmail --role roles/storage.objectUser" },
  @{ Note = 'Empty secret container (no value is set here)'; Check = "gcloud secrets describe $Secret --project $Project";
     Cmd  = "gcloud secrets create $Secret --replication-policy automatic --project $Project" },
  @{ Note = 'Job may read that one secret only';
     Cmd  = "gcloud secrets add-iam-policy-binding $Secret --member serviceAccount:$JobSaEmail --role roles/secretmanager.secretAccessor --project $Project" },
  @{ Note = 'Image repository'; Check = "gcloud artifacts repositories describe $Repo --location $Region --project $Project";
     Cmd  = "gcloud artifacts repositories create $Repo --repository-format docker --location $Region --project $Project" },
  @{ Note = 'Build the image (context is the crosspost folder)';
     Cmd  = "gcloud builds submit crosspost --tag $Image --project $Project" },
  @{ Note = "Cloud Run job (CROSSPOST_LIVE=$LiveFlag; 0 means dry run)";
     Cmd  = "gcloud run jobs deploy $Job --image $Image --region $Region --project $Project --service-account $JobSaEmail --max-retries 0 --task-timeout 300 --set-env-vars CROSSPOST_SINCE=$Since,CROSSPOST_LIVE=$LiveFlag,LEDGER_URI=gs://$Bucket/ledger.json --set-secrets DEVTO_API_KEY=$Secret`:latest" },
  @{ Note = 'Scheduler may run only this job';
     Cmd  = "gcloud run jobs add-iam-policy-binding $Job --region $Region --project $Project --member serviceAccount:$InvokerSaEmail --role roles/run.invoker" },
  @{ Note = 'Trigger every 15 minutes'; Check = "gcloud scheduler jobs describe $Job-trigger --location $Region --project $Project";
     Cmd  = "gcloud scheduler jobs create http $Job-trigger --location $Region --project $Project --schedule `"*/15 * * * *`" --uri `"https://run.googleapis.com/v2/projects/$Project/locations/$Region/jobs/${Job}:run`" --http-method POST --oauth-service-account-email $InvokerSaEmail" },
  @{ Note = "Email channel for failures (policy JSON is written to $PolicyFile only with -Apply)";
     Cmd  = "gcloud beta monitoring channels create --display-name `"$Job alerts`" --type email --channel-labels email_address=$AlertEmail --project $Project" },
  @{ Note = 'Alert policy for failed runs; attach the channel id printed above';
     Cmd  = "gcloud alpha monitoring policies create --policy-from-file $PolicyFile --notification-channels <CHANNEL_ID_FROM_PREVIOUS_STEP> --project $Project" }
)

Write-Host "# Dev.to cross-post deployment for project '$Project', region '$Region'"
if (-not $Apply) { Write-Host '# DRY RUN: printing only. Nothing is executed. Re-run with -Apply to execute.' }
Write-Host "# After the secret container exists, add the key yourself (never via this script):"
Write-Host "#   gcloud secrets versions add $Secret --data-file=- --project $Project"
Write-Host ''

$channelId = $null
foreach ($c in $Commands) {
  Write-Host "# $($c.Note)"
  Write-Host $c.Cmd
  Write-Host ''
  if ($Apply) {
    if ($c.Check) {
      & { $ErrorActionPreference = 'Continue'; Invoke-Expression "$($c.Check) 2>&1" | Out-Null }
      if ($LASTEXITCODE -eq 0) { Write-Host '#   already exists, skipped'; Write-Host ''; continue }
    }
    if ($c.Cmd -like 'gcloud run jobs deploy*') {
      $v = & { $ErrorActionPreference = 'Continue'
               gcloud secrets versions list $Secret --filter=state:enabled --limit=1 --format='value(name)' --project $Project 2>$null }
      if (-not $v) {
        throw "Secret $Secret has no key yet. Add it (gcloud secrets versions add $Secret --data-file=- --project $Project), then re-run."
      }
    }
    if ($c.Cmd -like '*monitoring channels create*' -or $c.Cmd -like '*monitoring policies*') {
      $existing = & { $ErrorActionPreference = 'Continue'
        gcloud alpha monitoring policies list --project $Project --filter="displayName=`"$Job failed run`"" --format='value(name)' 2>$null }
      if ($existing) { Write-Host '#   alert policy already exists, skipped'; Write-Host ''; continue }
    }
    if ($c.Cmd -like '*monitoring policies*') {
      Set-Content -Path $PolicyFile -Value $Policy -Encoding utf8
      if (-not $channelId) { throw 'No notification channel id was captured.' }
      $c.Cmd = $c.Cmd.Replace('<CHANNEL_ID_FROM_PREVIOUS_STEP>', $channelId)
    }
    $out = & { $ErrorActionPreference = 'Continue'; Invoke-Expression "$($c.Cmd) 2>&1" }
    if ($LASTEXITCODE -ne 0) { $out | Write-Host; throw "Command failed: $($c.Note)" }
    if ($c.Cmd -like '*monitoring channels create*') {
      $channelId = ($out | Out-String | Select-String -Pattern 'projects/[^\s\]]+/notificationChannels/\d+').Matches[0].Value
    }
  }
}
Write-Host '# Done. Rollback: gcloud scheduler jobs pause' "$Job-trigger --location $Region --project $Project"
