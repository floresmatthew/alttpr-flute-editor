<#
.SYNOPSIS
  Builds, pushes and deploys the next version of the flute library to Elastic Beanstalk.

.DESCRIPTION
  Run from anywhere:  .\deploy\deploy.ps1
  It works out everything it can on its own:
    - the AWS account, from your sign-in, and the region, from your AWS CLI settings
    - the ECR repository, from the image in Dockerrun.aws.json, which holds only "repo:tag"
      (no account number), so the file is safe to commit
    - the next version (v1, v2, ...): one past the highest of Dockerrun.aws.json, the tags in ECR
      and the Beanstalk application versions, so a label is never reused
    - the Beanstalk application and environment (when the account has just one)
    - ARM or Intel, from the environment's instance type
    - the S3 bucket Beanstalk uses for bundles
  Then: tests, ECR sign-in, build and push, Dockerrun.aws.json (repo:tag) and flute-eb.zip
  (the same file with the full ECR image name, which Beanstalk needs), upload,
  deploy, wait, and a /healthz check. It asks once before it changes anything in AWS.

  First it checks the AWS sign-in. If there is none, it opens the browser with "aws sso login"
  (for an SSO profile) or "aws login" (AWS CLI 2.32 or later). The account and region it shows
  are the ones it deploys to.

  Needs: the AWS CLI and Docker Desktop. It stores no credentials.

.PARAMETER Environment
  Beanstalk environment name. Only needed when the region has more than one.
.PARAMETER Region
  AWS region. By default AWS_REGION, then the AWS CLI's configured region, then us-east-2.
.PARAMETER Platform
  linux/arm64 or linux/amd64. Only needed if the automatic choice is wrong.
.PARAMETER SkipTests
  Do not run pytest first.
.PARAMETER Yes
  Do not ask before deploying.
#>
param(
    [string]$Environment,
    [string]$Region,
    [ValidateSet("", "linux/arm64", "linux/amd64")][string]$Platform = "",
    [switch]$SkipTests,
    [switch]$Yes
)

$ErrorActionPreference = "Stop"
$deployDir = $PSScriptRoot
$serverDir = Split-Path $deployDir -Parent
$dockerrun = Join-Path $deployDir "Dockerrun.aws.json"
$bundle = Join-Path $deployDir "flute-eb.zip"

function Write-Step([string]$text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Stop-Deploy([string]$text) { Write-Host ""; Write-Host "Stopped: $text" -ForegroundColor Red; exit 1 }

# Runs the AWS CLI and returns its JSON output as objects. Stops on any error.
function Invoke-AwsJson([string[]]$CliArgs) {
    $out = & aws @CliArgs --region $script:region --output json
    if ($LASTEXITCODE -ne 0) { Stop-Deploy "aws $($CliArgs[0]) $($CliArgs[1]) failed (see above)." }
    $text = ($out -join "`n").Trim()
    if (-not $text) { return $null }
    return $text | ConvertFrom-Json
}
# Windows PowerShell 5.1 turns a native command's hidden error output into a script-stopping
# error when $ErrorActionPreference is Stop, so quiet checks run through this instead.
function Invoke-Quiet([scriptblock]$Block) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { & $Block 2>$null } catch { $global:LASTEXITCODE = 1 } finally { $ErrorActionPreference = $old }
}
function Get-VersionNumber([string]$label) {
    if ($label -match '^v(\d+)$') { return [int]$Matches[1] }
    return 0
}

# ---- what to deploy ------------------------------------------------------------------
foreach ($tool in "aws", "docker") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Stop-Deploy "$tool is not installed or not on PATH." }
}
$runText = [IO.File]::ReadAllText($dockerrun)
# "Name": "flute-library:v2" (an older file may still carry the full ECR name in front)
$namePattern = '"Name"\s*:\s*"(?:[^"/]+/)?(?<repo>[^:"/]+):(?<tag>[^"]+)"'
if ($runText -notmatch $namePattern) { Stop-Deploy "Could not find the image (repo:tag) in $dockerrun." }
$repo = $Matches.repo; $currentTag = $Matches.tag

$region = $Region
if (-not $region) { $region = $env:AWS_REGION }
if (-not $region) { $region = $env:AWS_DEFAULT_REGION }
if (-not $region) { $region = "$(Invoke-Quiet { aws configure get region })".Trim() }
if (-not $region) { $region = "us-east-2" }

# ---- AWS sign-in ---------------------------------------------------------------------------
# Returns the signed-in account number, or nothing if the CLI has no working sign-in.
function Get-AwsAccount {
    $id = Invoke-Quiet { aws sts get-caller-identity --region $script:region --query Account --output text }
    if ($LASTEXITCODE -eq 0 -and "$id".Trim() -match '^\d+$') { return "$id".Trim() }
    return $null
}
Write-Step "Checking the AWS sign-in"
$signedIn = Get-AwsAccount
if (-not $signedIn) {
    # An SSO profile signs in with "aws sso login"; anything else with "aws login". Both open the browser.
    $sso = Invoke-Quiet { aws configure get sso_session }
    if (-not "$sso".Trim()) { $sso = Invoke-Quiet { aws configure get sso_start_url } }
    if ("$sso".Trim()) {
        Write-Host "    not signed in, so opening the browser for: aws sso login"
        aws sso login
    } else {
        Write-Host "    not signed in, so opening the browser for: aws login"
        aws login --region $region
    }
    if ($LASTEXITCODE -ne 0) { Stop-Deploy "the AWS sign-in did not finish. Nothing was changed." }
    $signedIn = Get-AwsAccount
    if (-not $signedIn) { Stop-Deploy "still not signed in to AWS after the login. Nothing was changed." }
}
$account = $signedIn
$registry = "$account.dkr.ecr.$region.amazonaws.com"
Write-Host "    signed in to account $account, region $region"

Write-Step "Looking up the Beanstalk environment"
$envs = @((Invoke-AwsJson @("elasticbeanstalk", "describe-environments", "--no-include-deleted")).Environments |
    Where-Object { $_.Status -ne "Terminated" })
if ($Environment) { $envs = @($envs | Where-Object { $_.EnvironmentName -eq $Environment }) }
if ($envs.Count -eq 0) { Stop-Deploy "No Beanstalk environment found in $region$(if ($Environment) { " named $Environment" })." }
if ($envs.Count -gt 1) {
    Stop-Deploy ("More than one environment: " + (($envs | ForEach-Object { $_.EnvironmentName }) -join ", ") +
        ". Run again with -Environment <name>.")
}
$envName = $envs[0].EnvironmentName; $appName = $envs[0].ApplicationName; $cname = $envs[0].CNAME
Write-Host "    $appName / $envName ($cname)"

if (-not $Platform) {
    $settings = Invoke-AwsJson @("elasticbeanstalk", "describe-configuration-settings",
        "--application-name", $appName, "--environment-name", $envName)
    $types = @($settings.ConfigurationSettings[0].OptionSettings |
        Where-Object { $_.OptionName -in @("InstanceTypes", "InstanceType") -and $_.Value } |
        ForEach-Object { $_.Value })
    $first = (($types | Select-Object -First 1) -split ',')[0].Trim()
    if ($first -match '^(a1|[a-z]+\d+g[a-z]*)\.') { $Platform = "linux/arm64" } else { $Platform = "linux/amd64" }
    Write-Host "    instance type $first, so building for $Platform"
}

Write-Step "Picking the next version"
$known = @($currentTag)
$tags = Invoke-AwsJson @("ecr", "describe-images", "--repository-name", $repo, "--query", "imageDetails[].imageTags[]")
if ($tags) { $known += $tags }
$labels = Invoke-AwsJson @("elasticbeanstalk", "describe-application-versions", "--application-name", $appName,
    "--query", "ApplicationVersions[].VersionLabel")
if ($labels) { $known += $labels }
$highest = ($known | ForEach-Object { Get-VersionNumber $_ } | Measure-Object -Maximum).Maximum
$version = "v$([int]$highest + 1)"
$image = "$registry/${repo}:$version"
Write-Host "    live in Dockerrun.aws.json: $currentTag, highest anywhere: v$highest, next: $version"

# ---- tests ---------------------------------------------------------------------------
if (-not $SkipTests) {
    Write-Step "Running the tests"
    $py = Join-Path $serverDir ".venv\Scripts\python.exe"
    if (-not (Test-Path $py)) { $py = "python" }
    Invoke-Quiet { & $py -c "import pytest, flask, sqlalchemy" }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "    pytest or the app's packages are not installed for $py, so the tests were skipped." -ForegroundColor Yellow
    } else {
        Push-Location $serverDir
        try { & $py -m pytest -q -p no:cacheprovider } finally { Pop-Location }
        if ($LASTEXITCODE -ne 0) { Stop-Deploy "the tests failed. Nothing was built or deployed." }
    }
}

# ---- the one question ------------------------------------------------------------------
if (-not $Yes) {
    Write-Host ""
    $answer = Read-Host "Build $repo`:$version and deploy it to $envName (account $account, $region)? [Y/n]"
    if ($answer -and $answer -notmatch '^(y|yes)$') { Stop-Deploy "cancelled. Nothing was changed." }
}

# ---- build and push ----------------------------------------------------------------------
Write-Step "Signing Docker in to ECR"
aws ecr get-login-password --region $region | docker login --username AWS --password-stdin $registry
if ($LASTEXITCODE -ne 0) { Stop-Deploy "the ECR sign-in failed. Is the AWS CLI signed in?" }

Write-Step "Building and pushing $image"
docker buildx build --platform $Platform -t $image --push $serverDir
if ($LASTEXITCODE -ne 0) { Stop-Deploy "the build or push failed. Dockerrun.aws.json was not changed." }

# ---- bundle --------------------------------------------------------------------------------
Write-Step "Writing Dockerrun.aws.json and flute-eb.zip"
$utf8 = New-Object System.Text.UTF8Encoding $false   # no BOM
# The committed file keeps only repo:tag. The bundle gets the full ECR name, which Beanstalk needs.
[IO.File]::WriteAllText($dockerrun, ($runText -replace $namePattern, ('"Name": "' + "${repo}:$version" + '"')), $utf8)
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("flute-eb-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    $full = Join-Path $tmp "Dockerrun.aws.json"
    [IO.File]::WriteAllText($full, ($runText -replace $namePattern, ('"Name": "' + $image + '"')), $utf8)
    if (Test-Path $bundle) { Remove-Item $bundle -Force -Confirm:$false }
    Compress-Archive -Path $full -DestinationPath $bundle -ErrorAction Stop
} finally { Remove-Item $tmp -Recurse -Force -Confirm:$false }

# ---- deploy -------------------------------------------------------------------------------
Write-Step "Uploading the bundle"
$bucket = (Invoke-AwsJson @("elasticbeanstalk", "create-storage-location")).S3Bucket
$key = "$repo/$version.zip"
aws s3 cp $bundle "s3://$bucket/$key" --region $region
if ($LASTEXITCODE -ne 0) { Stop-Deploy "the upload to S3 failed. The image $image is pushed but not deployed." }

$commit = ""
if (Get-Command git -ErrorAction SilentlyContinue) { $commit = Invoke-Quiet { git -C $serverDir rev-parse --short HEAD } }
$description = "Deployed $(Get-Date -Format 'yyyy-MM-dd HH:mm')$(if ($commit) { " from commit $commit" })"
$null = Invoke-AwsJson @("elasticbeanstalk", "create-application-version", "--application-name", $appName,
    "--version-label", $version, "--description", $description,
    "--source-bundle", "S3Bucket=$bucket,S3Key=$key")

Write-Step "Deploying $version to $envName"
$null = Invoke-AwsJson @("elasticbeanstalk", "update-environment", "--environment-name", $envName, "--version-label", $version)
Write-Host "    waiting for Beanstalk to finish (usually 1 to 3 minutes)..."
aws elasticbeanstalk wait environment-updated --environment-names $envName --region $region
if ($LASTEXITCODE -ne 0) { Write-Host "    the wait timed out; check the Beanstalk console." -ForegroundColor Yellow }

$now = (Invoke-AwsJson @("elasticbeanstalk", "describe-environments", "--environment-names", $envName)).Environments[0]
Write-Host "    status $($now.Status), health $($now.Health), running $($now.VersionLabel)"
if ($now.VersionLabel -ne $version) { Stop-Deploy "the environment is not running $version. Check its events in the console." }

try {
    $r = Invoke-WebRequest "http://$cname/healthz" -UseBasicParsing -TimeoutSec 20
    Write-Host "    /healthz answered $($r.StatusCode)"
} catch {
    Write-Host "    /healthz did not answer: $($_.Exception.Message)" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Deployed $version. To roll back: Beanstalk console > Application versions > pick the old one > Deploy." -ForegroundColor Green
