# =============================================================
#  D&D AI Assistant - Setup automatico (Windows / PowerShell)
# =============================================================
#  - Instala Python (se faltar)
#  - Instala Ollama (se faltar) e inicia o servico
#  - Cria virtualenv .venv e instala dependencias
#  - Baixa os modelos llama3 e nomic-embed-text
#  - Processa o PDF e popula o ChromaDB
# =============================================================

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

function Write-Step($msg) {
    Write-Host ""
    Write-Host ">>> $msg" -ForegroundColor Cyan
}

function Test-Command($name) {
    return [bool](Get-Command $name -ErrorAction SilentlyContinue)
}

function Refresh-Path {
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" +
                [System.Environment]::GetEnvironmentVariable("Path","User")
}

# -----------------------------------------------------------------
# 1) PYTHON
# -----------------------------------------------------------------
Write-Step "Verificando Python..."
if (-not (Test-Command python)) {
    Write-Host "Python nao encontrado. Tentando instalar via winget..."
    if (Test-Command winget) {
        winget install -e --id Python.Python.3.11 --accept-source-agreements --accept-package-agreements
        Refresh-Path
    } else {
        Write-Host "winget nao disponivel. Instale Python 3.11+ manualmente:" -ForegroundColor Yellow
        Write-Host "  https://www.python.org/downloads/" -ForegroundColor Yellow
        exit 1
    }
}

if (-not (Test-Command python)) {
    Write-Host "Python ainda nao detectado no PATH. Reinicie o terminal e rode setup.bat de novo." -ForegroundColor Yellow
    exit 1
}

$pyVersion = (python --version) 2>&1
Write-Host "Python OK: $pyVersion"

# -----------------------------------------------------------------
# 2) OLLAMA
# -----------------------------------------------------------------
Write-Step "Verificando Ollama..."
if (-not (Test-Command ollama)) {
    Write-Host "Ollama nao encontrado. Instalando..."
    if (Test-Command winget) {
        winget install -e --id Ollama.Ollama --accept-source-agreements --accept-package-agreements
        Refresh-Path
    } else {
        $installer = Join-Path $env:TEMP "OllamaSetup.exe"
        Write-Host "Baixando instalador do Ollama..."
        Invoke-WebRequest -Uri "https://ollama.com/download/OllamaSetup.exe" -OutFile $installer
        Write-Host "Executando instalador (modo silencioso)..."
        Start-Process -FilePath $installer -ArgumentList "/SILENT" -Wait
        Refresh-Path
    }
}

if (-not (Test-Command ollama)) {
    Write-Host "Ollama instalado, mas nao esta no PATH. Reinicie o terminal e rode setup.bat de novo." -ForegroundColor Yellow
    exit 1
}

# Configura variaveis benificas para o Ollama no perfil do usuario
Write-Step "Configurando variaveis de ambiente do Ollama..."
[Environment]::SetEnvironmentVariable("OLLAMA_FLASH_ATTENTION", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", "30m", "User")
# ROCm na AMD: sem isto o app na bandeja sobe com OLLAMA_LLM_LIBRARY vazio e pode ficar so em CPU (0 B VRAM no log).
[Environment]::SetEnvironmentVariable("OLLAMA_LLM_LIBRARY", "rocm", "User")
$rocbLib = "C:\Program Files\AMD\ROCm\7.1\bin\rocblas\library"
if (Test-Path $rocbLib) {
    [Environment]::SetEnvironmentVariable("ROCBLAS_TENSILE_LIBPATH", $rocbLib, "User")
    Write-Host "  ROCBLAS_TENSILE_LIBPATH -> $rocbLib"
} else {
    Write-Host "  (HIP SDK nao encontrado em $rocbLib — pule ou instale AMD HIP SDK para gfx12)" -ForegroundColor Yellow
}
# Remove workaround antigo que desativava HIP
$hipOld = [Environment]::GetEnvironmentVariable("HIP_VISIBLE_DEVICES", "User")
if ($hipOld -eq "-1") {
    [Environment]::SetEnvironmentVariable("HIP_VISIBLE_DEVICES", $null, "User")
    Write-Host "  Removido HIP_VISIBLE_DEVICES=-1 do perfil."
}
$env:OLLAMA_FLASH_ATTENTION = "1"
$env:OLLAMA_KEEP_ALIVE = "30m"
$env:OLLAMA_LLM_LIBRARY = "rocm"
if (Test-Path $rocbLib) { $env:ROCBLAS_TENSILE_LIBPATH = $rocbLib }

$gpus = Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name
Write-Host "GPU detectada: $gpus"

# Garante que o servico do Ollama esta rodando
Write-Step "Garantindo que o Ollama esta rodando..."
$ollamaProc = Get-Process ollama -ErrorAction SilentlyContinue
if (-not $ollamaProc) {
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep -Seconds 4
}
Write-Host "Ollama OK."

# -----------------------------------------------------------------
# 3) VIRTUALENV + DEPENDENCIAS
# -----------------------------------------------------------------
Write-Step "Criando virtualenv (.venv)..."
if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Falha ao criar virtualenv." -ForegroundColor Red
    exit 1
}

Write-Step "Atualizando pip e instalando dependencias..."
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r requirements.txt

# -----------------------------------------------------------------
# 4) BAIXAR MODELOS
# -----------------------------------------------------------------
Write-Step "Baixando modelo 'qwen2.5:14b' (~8.3 GB, pode demorar)..."
Write-Host "  -> Excelente em PT-BR, world-building e saida JSON estruturada."
Write-Host "  -> Requer ~10 GB de VRAM. Se sua GPU for menor, edite"
Write-Host "     main.py e troque para 'qwen2.5:7b' (~4.9 GB de VRAM)."
ollama pull qwen2.5:14b

Write-Step "Baixando modelo 'nomic-embed-text' (~270 MB)..."
ollama pull nomic-embed-text

# -----------------------------------------------------------------
# 5) INGESTAO DO PDF
# -----------------------------------------------------------------
Write-Step "Processando PDF e populando ChromaDB..."
& $venvPython ingest.py

Write-Host ""
Write-Host "==============================================" -ForegroundColor Green
Write-Host " Setup completo. Use 'run.bat' para iniciar." -ForegroundColor Green
Write-Host "==============================================" -ForegroundColor Green
