# Problema de GPU: AMD RX 9070 XT + Ollama no Windows

> Documento técnico explicando o problema de performance que estava
> acontecendo, como foi diagnosticado e o que foi feito.

---

## TL;DR

A **AMD Radeon RX 9070 XT** (RDNA 4, lançada em Março/2025) é uma placa
nova demais para o suporte ROCm do Ollama no Windows. O Ollama estava
detectando a GPU, falhando ao inicializar e **caindo silenciosamente
para CPU**, sem avisar — fazendo a inferência rodar a 5 tok/s em vez
dos 30+ tok/s que a placa pode entregar.

A solução foi **forçar o backend Vulkan** (que está embutido no Ollama
mas precisa ser ativado por env var) e **desabilitar o tray app** do
Ollama (que ignorava nossas variáveis de ambiente).

---

## 1. Sintoma

O assistente estava respondendo em **5–10 tokens por segundo**.
Para uma resposta de ~1000 tokens isso dava **3 minutos de espera**.
Esperado para a RX 9070 XT em condições normais: **30–50 tok/s**.

Exemplo real do output do assistente antes do fix:

```
[chat] 183.1s total | TTFT 16.6s | ~1022 tok | 6.1 tok/s | GPU
```

O TTFT (Time To First Token) de 16 segundos e a taxa de 6 tok/s são
características de execução em CPU.

---

## 2. Por que era difícil de detectar

### O `ollama ps` mente

```
NAME          SIZE      PROCESSOR    CONTEXT
qwen2.5:7b    4.9 GB    100% GPU     4096
```

Esse `100% GPU` na verdade reflete **alocação de VRAM**, não onde o
compute está rodando. O modelo pode estar com VRAM reservada e ainda
assim toda a computação acontecendo no CPU.

### Único lugar que diz a verdade

Os logs em `%LOCALAPPDATA%\Ollama\server.log` mostram a realidade:

```
load_backend: loaded CPU backend from ggml-cpu-alderlake.dll
offloading 0 repeating layers to GPU
offloading output layer to CPU
offloaded 0/29 layers to GPU
```

Tradução: zero layers de qwen2.5:7b foram para a GPU. Tudo CPU.

---

## 3. Diagnóstico passo a passo

### 3.1 Identificação da GPU

```powershell
Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM
```

Resultado: `AMD Radeon RX 9070 XT`. Placa de Março/2025 com 16 GB VRAM,
arquitetura **RDNA 4** (LLVM target `gfx1201`).

### 3.2 Status oficial do Ollama para essa placa

A 9070 XT está **listada** como suportada na [documentação oficial do
Ollama](https://docs.ollama.com/gpu), mas existem múltiplas issues em
aberto no GitHub mostrando que na prática não funciona no Windows:

- [ollama#9812](https://github.com/ollama/ollama/issues/9812) — RX 9070/XT support
- [ollama#12573](https://github.com/ollama/ollama/issues/12573) — ROCm with 9070 xt windows
- [ollama#13920](https://github.com/ollama/ollama/issues/13920) — ROCm fails to initialize on RX 9070 XT
- [ollama#14439](https://github.com/ollama/ollama/issues/14439) — ROCm 7.1 / HIP Error on RX 9000 Series

O problema raiz: a AMD ainda não publicou o **HIP SDK** com suporte
oficial a `gfx1200` / `gfx1201` no Windows. O Ollama tenta usar a
biblioteca ROCm que vem empacotada com ele, ela falha ao inicializar
para a 9070 XT, e o Ollama então marca a placa como inválida e usa
CPU.

### 3.3 Verificação dos logs

No log do servidor, encontramos a confissão:

```
filtering device which didn't fully initialize
inference compute: id=cpu library=cpu
entering low vram mode
total vram = 0 B
```

Tradução: "achei a GPU mas não consegui inicializar, vou usar só CPU."

### 3.4 Vulkan está embutido no Ollama mas não estava ativo

Listando o diretório de bibliotecas do Ollama:

```
C:\Users\<user>\AppData\Local\Programs\Ollama\lib\ollama\vulkan\
  ggml-vulkan.dll    52 MB
  vulkan-1.dll       1.6 MB
```

O backend Vulkan está pronto, mas é **experimental** e desativado por
padrão. Mensagem no log:

```
experimental Vulkan support disabled. To enable, set OLLAMA_VULKAN=1
```

---

## 4. Por que setar a env var "no usuário" não bastava

Esse foi o ponto que mais demorou pra entender.

### O tray app do Ollama

Quando você instala o Ollama no Windows, ele cria um **atalho de
startup**:

```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Ollama.lnk
  -> ollama app.exe
```

`ollama app.exe` é um tray icon que **gerencia o `ollama serve`**.
Quando o Windows inicia, esse tray sobe automaticamente e dispara o
servidor. Esse servidor **herda o ambiente do tray**, que foi iniciado
no momento do logon.

### O ciclo vicioso

1. Setamos `OLLAMA_VULKAN=1` no perfil do usuário (registro do Windows)
2. Matamos o `ollama serve` atual
3. Tentamos subir um novo `ollama serve` manualmente
4. **O tray app respawna o servidor sem nossas env vars**
5. Resultado: env var no perfil mas servidor real ignorando ela
6. Logs continuam mostrando `OLLAMA_VULKAN:false` ⚰️

A "prova final" do problema:

```powershell
# Nosso servidor esperado (com env vars)
PID 28896 - iniciado às 04:43:16

# Mas o que ESTAVA recebendo as requests:
Get-NetTCPConnection -LocalPort 11434
# Mostrou outro PID, do tray app
```

E nos logs, a última entrada de `server config` ainda mostrava
`OLLAMA_VULKAN:false`.

---

## 5. Solução aplicada

### 5.1 Variáveis de ambiente no perfil do usuário

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_VULKAN", "1", "User")
[Environment]::SetEnvironmentVariable("HIP_VISIBLE_DEVICES", "-1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_FLASH_ATTENTION", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", "30m", "User")
```

| Variável | Por quê |
|---|---|
| `OLLAMA_VULKAN=1` | Liga o backend Vulkan (experimental mas estável para AMD) |
| `HIP_VISIBLE_DEVICES=-1` | Desliga o ROCm quebrado (impede que ele tente carregar e falhar) |
| `OLLAMA_FLASH_ATTENTION=1` | ~30% mais rápido em geração de tokens |
| `OLLAMA_KEEP_ALIVE=30m` | Mantém modelo na VRAM por 30min entre requests |

### 5.2 Tray app desabilitado

```powershell
$lnk = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\Ollama.lnk"
Move-Item $lnk "$lnk.disabled"
```

Renomear (não deletar) permite reverter facilmente se precisar.

### 5.3 `run.bat` e `import.bat` agora são donos do ciclo

Em vez de depender do tray app, os scripts de execução do projeto agora:

1. Setam as env vars na sessão do batch
2. Matam qualquer `ollama.exe` rodando (`taskkill /F /IM ollama.exe`)
3. Sobem um `ollama serve` novo a partir desse batch — que **herda**
   as env vars
4. Aguardam ~4 segundos e iniciam o Python

Isso garante que toda execução do projeto começa com Vulkan ativo,
independente do que o sistema fez antes.

### 5.4 Confirmação no log

Após o fix, o log mostra:

```
server config env="map[... OLLAMA_VULKAN:true HIP_VISIBLE_DEVICES:-1 ...]"
load_backend: loaded Vulkan backend from ...\vulkan\ggml-vulkan.dll
inference compute id=00000000-0300-0000-0000-000000000000 library=Vulkan
  name=Vulkan0 description="AMD Radeon RX 9070 XT"
  total="15.9 GiB" available="15.1 GiB" type=discrete
load_tensors: offloaded 29/29 layers to GPU
```

29/29 layers na GPU. Funcionando.

---

## 6. Performance real (após o fix)

| Cenário | Eval rate | Comentário |
|---|---|---|
| **CPU puro (antes)** | 5 tok/s | Ryzen + ROCm quebrado |
| **Vulkan (depois)** | 10 tok/s | RX 9070 XT em RDNA 4 |
| **ROCm funcionando (esperado)** | 30–50 tok/s | Quando AMD corrigir o HIP SDK |
| **NVIDIA RTX 4070+** | 50–80 tok/s | Para comparação |

**Verdade desconfortável:** os 10 tok/s são **2x melhor que CPU** mas
ainda **3-5x abaixo** do potencial real da placa. O backend Vulkan no
RDNA 4 ainda é jovem; a maioria dos kernels ainda não foi otimizada
para essa arquitetura.

### Como ganhar mais velocidade enquanto isso

Em ordem de impacto:

1. **Modelo menor**: trocar `qwen2.5:7b` (Q4, 4.9 GB) por
   `qwen2.5:7b-instruct-q3_K_M` (Q3, 3.3 GB). Menos memory bandwidth
   = ~30% mais rápido. Editar a constante `CHAT_MODEL` no topo do
   `main.py`.
2. **Modelo de 3B**: `qwen2.5:3b` é ~50% mais rápido mas com queda
   considerável de qualidade.
3. **Aguardar atualizações** do AMD HIP SDK e do Ollama. Quando ROCm
   funcionar, performance triplicará automaticamente.

---

## 7. Como verificar se está tudo certo (no futuro)

### 7.1 Verificação rápida (terminal)

```powershell
ollama ps
# NÃO confie 100% no "GPU" daqui (mente sobre compute)
```

### 7.2 Verificação confiável (logs)

```powershell
$log = "$env:LOCALAPPDATA\Ollama\server.log"
Select-String -Path $log -Pattern "load_backend|offloaded|OLLAMA_VULKAN" |
  Select-Object -Last 10
```

Você deve ver:
- `load_backend: loaded Vulkan backend` (não `loaded CPU backend`)
- `offloaded 29/29 layers to GPU` (não `0/29`)
- `OLLAMA_VULKAN:true` (não `false`)

### 7.3 Pelo próprio assistente

Cada resposta do `main.py` agora termina com:

```
[chat] 4.2s total | TTFT 1.1s | ~245 tok | 58.3 tok/s | GPU
```

- Se **tok/s ≥ 25**: tudo certo
- Se **tok/s ≤ 12**: pode estar em CPU disfarçado, ou Vulkan
  subutilizado — verificar logs
- O label `GPU` / `CPU` / `MIXED` no fim é lido do `ollama ps` na hora

### 7.4 Comando `/status` dentro do assistente

Durante o chat, digite:

```
/status
```

Ele roda `ollama ps` ao vivo e mostra o status dos modelos carregados.

---

## 8. Quando isso for resolvido

Quando a AMD finalmente publicar um HIP SDK no Windows com suporte
nativo a `gfx1200` / `gfx1201`, o Ollama deve voltar a usar ROCm
automaticamente — que é mais rápido que Vulkan.

Para reverter ao default quando isso acontecer:

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_VULKAN", $null, "User")
[Environment]::SetEnvironmentVariable("HIP_VISIBLE_DEVICES", $null, "User")

# Reabilitar o tray app:
$lnk = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\Ollama.lnk"
Move-Item "$lnk.disabled" $lnk
```

Mas até lá, Vulkan é o caminho.

---

## 9. Lições aprendidas

1. **`ollama ps` não é fonte da verdade** — ele reporta VRAM, não
   compute. Sempre confirme via logs.
2. **Tray apps no Windows quebram env vars** — qualquer aplicação
   que auto-inicia no logon herda o ambiente daquele momento; setar
   variáveis depois não afeta processos que ela spawna.
3. **GPUs muito novas têm suporte ruim** em ferramentas de ML por
   meses depois do lançamento. RDNA 4 saiu há ~14 meses e ainda está
   em transição.
4. **Suporte oficial ≠ funciona** — uma placa pode estar listada como
   "suportada" e ainda assim falhar silenciosamente em produção.
   Sempre teste com benchmark real.
