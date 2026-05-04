# Aplica no PERFIL DO USUARIO (registro) as variaveis que o Ollama precisa para ROCm na AMD,
# para que funcione mesmo quando o servidor sobe pelo app na bandeja (nao so pelo run.bat).
# Execute:  powershell -ExecutionPolicy Bypass -File .\apply_ollama_rocm_user_env.ps1
# Depois: feche o Ollama por completo (bandeja -> Quit) ou reinicie o PC e abra o Ollama de novo.

$ErrorActionPreference = "Stop"

function Set-UserEnv($name, $value) {
    [Environment]::SetEnvironmentVariable($name, $value, "User")
    Write-Host "  User  $name=$value" -ForegroundColor Green
}

function Clear-UserEnv($name) {
    [Environment]::SetEnvironmentVariable($name, $null, "User")
    Write-Host "  User  $name (removido)" -ForegroundColor Yellow
}

Write-Host "`n=== Ollama ROCm - perfil do usuario ===" -ForegroundColor Cyan

# Workaround antigo que escondia a GPU do HIP
$hip = [Environment]::GetEnvironmentVariable("HIP_VISIBLE_DEVICES", "User")
if ($hip -eq "-1") {
    Write-Host "Removendo HIP_VISIBLE_DEVICES=-1 (bloqueava ROCm)..." -ForegroundColor Yellow
    Clear-UserEnv "HIP_VISIBLE_DEVICES"
}

Set-UserEnv "OLLAMA_LLM_LIBRARY" "rocm"

$rocbCandidates = @(
    "C:\Program Files\AMD\ROCm\7.1\bin\rocblas\library",
    "C:\Program Files\AMD\ROCm\7.0\bin\rocblas\library",
    "C:\Program Files\AMD\ROCm\6.3\bin\rocblas\library"
)
$rocb = $null
foreach ($p in $rocbCandidates) {
    if (Test-Path $p) { $rocb = $p; break }
}
if ($rocb) {
    Set-UserEnv "ROCBLAS_TENSILE_LIBPATH" $rocb
} else {
    Write-Host "  AVISO: pasta rocblas\library do HIP SDK nao encontrada." -ForegroundColor Yellow
    Write-Host "  Instale o AMD HIP SDK / ROCm ou defina ROCBLAS_TENSILE_LIBPATH manualmente." -ForegroundColor Yellow
}

# RDNA 4 (9070 XT): so define se ainda nao existir no usuario
$hsa = [Environment]::GetEnvironmentVariable("HSA_OVERRIDE_GFX_VERSION", "User")
if (-not $hsa) {
    Set-UserEnv "HSA_OVERRIDE_GFX_VERSION" "12.0.1"
    Write-Host '  (Se der erro no Ollama: remova HSA_OVERRIDE_GFX_VERSION nas Variaveis de ambiente do Windows.)' -ForegroundColor DarkGray
} else {
    Write-Host "  User  HSA_OVERRIDE_GFX_VERSION ja definido: $hsa (mantido)" -ForegroundColor DarkGray
}

Write-Host "`nConcluido. Feche o Ollama (Quit na bandeja) e abra de novo, ou reinicie." -ForegroundColor Green
$logHint = Join-Path $env:LOCALAPPDATA "Ollama\server.log"
Write-Host "Confirme em $logHint : OLLAMA_LLM_LIBRARY:rocm e inference compute com a sua GPU." -ForegroundColor Green
Write-Host ""
