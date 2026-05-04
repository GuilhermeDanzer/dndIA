# Limpeza de overrides de ambiente que podem atrapalhar o ROCm no Ollama (Windows).
# Uso (recomendado): PowerShell como Administrador
#   powershell -ExecutionPolicy Bypass -File .\limpar_registro.ps1

$ErrorActionPreference = "Continue"

function Clear-VarAllScopes {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name
    )

    Write-Host ""
    Write-Host ">> Limpando variavel: $Name" -ForegroundColor Cyan

    try {
        Remove-Item "Env:$Name" -ErrorAction SilentlyContinue
        Write-Host "  - Sessao atual: OK"
    } catch {
        Write-Host "  - Sessao atual: falhou ($($_.Exception.Message))" -ForegroundColor Yellow
    }

    try {
        [Environment]::SetEnvironmentVariable($Name, $null, "User")
        Write-Host "  - Escopo User: OK"
    } catch {
        Write-Host "  - Escopo User: falhou ($($_.Exception.Message))" -ForegroundColor Yellow
    }

    try {
        [Environment]::SetEnvironmentVariable($Name, $null, "Machine")
        Write-Host "  - Escopo Machine: OK"
    } catch {
        Write-Host "  - Escopo Machine: falhou (rode como Admin) - $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

Write-Host "============================================================" -ForegroundColor Green
Write-Host " Limpeza de overrides ROCm / Ollama (Registro + Sessao)" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green

foreach ($v in @(
        "ROCBLAS_TENSILE_LIBPATH",
        "HSA_OVERRIDE_GFX_VERSION",
        "ROCR_VISIBLE_DEVICES",
        "GGML_VK_VISIBLE_DEVICES"
    )) {
    Clear-VarAllScopes -Name $v
}

Write-Host ""
Write-Host ">> Encerrando processos do Ollama..." -ForegroundColor Cyan
try {
    taskkill /F /IM "ollama.exe" /T | Out-Null
    Write-Host "  - ollama.exe finalizado (ou nao estava em execucao)."
} catch {
    Write-Host "  - ollama.exe: erro ao finalizar ($($_.Exception.Message))" -ForegroundColor Yellow
}

try {
    taskkill /F /IM "ollama app.exe" /T | Out-Null
    Write-Host "  - ollama app.exe finalizado (ou nao estava em execucao)."
} catch {
    Write-Host "  - ollama app.exe: erro ao finalizar ($($_.Exception.Message))" -ForegroundColor Yellow
}

Write-Host ""
Write-Host ">> Estado final (User/Machine):" -ForegroundColor Cyan
foreach ($name in @("ROCBLAS_TENSILE_LIBPATH", "HSA_OVERRIDE_GFX_VERSION", "ROCR_VISIBLE_DEVICES", "GGML_VK_VISIBLE_DEVICES")) {
    $u = [Environment]::GetEnvironmentVariable($name, "User")
    $m = [Environment]::GetEnvironmentVariable($name, "Machine")
    if ([string]::IsNullOrWhiteSpace($u)) { $u = "<vazio>" }
    if ([string]::IsNullOrWhiteSpace($m)) { $m = "<vazio>" }
    Write-Host ("  - {0,-28} User={1} | Machine={2}" -f $name, $u, $m)
}

Write-Host ""
Write-Host "Concluido. Abra uma NOVA janela de terminal e rode run.bat/import.bat." -ForegroundColor Green
