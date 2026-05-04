# Solução: Ollama + AMD RX 9070 XT (ROCm) no Windows — GPU em vez de CPU

Guia para guardar quando o assistente voltar a ficar **lento (CPU)**, `ollama ps` mostrar **100% CPU**, ou o log mostrar **`total_vram=0 B`** e só **`library=cpu`**.

---

## TL;DR

1. O servidor do Ollama **precisa** das variáveis **`OLLAMA_LLM_LIBRARY=rocm`**, **`ROCBLAS_TENSILE_LIBPATH`** (pasta `rocblas\library` do HIP SDK) e, na **RX 9070 XT**, **`HSA_OVERRIDE_GFX_VERSION=12.0.1`**.
2. Se o Ollama subir pela **app na bandeja** ou pelo arranque do Windows **sem** essas variáveis no **perfil do utilizador**, o log fica com **`OLLAMA_LLM_LIBRARY:` vazio** → o runtime **não expõe VRAM** → cai em **CPU**.
3. Correr **`apply_ollama_rocm_user_env.ps1`** (uma vez) e/ou usar sempre **`run.bat`** (que chama `ollama_env.bat`) resolve.
4. Depois de mudar variáveis no registo: **Quit** no Ollama da bandeja (ou reiniciar o PC) para o processo novo **herdar** o ambiente.

---

## Sintomas

- Respostas tipo **3–8 tok/s**, **TTFT dezenas de segundos**, chat “travado”.
- Linha de stats do assistente: **`CPU`** em vez de **`GPU`**.
- `ollama ps` com modelo em **100% CPU** (em cenários de falha total).
- Ficheiro **`%LOCALAPPDATA%\Ollama\server.log`** na arranque do servidor:
  - `OLLAMA_LLM_LIBRARY:` **vazio** no `server config env=...`
  - `msg="vram-based default context" total_vram="0 B"`
  - `inference compute` só com **`library=cpu`**
  - `load_backend: loaded CPU backend` e **0 layers** na GPU para o LLM.

Quando está **bem**, o mesmo log mostra algo como:

- `OLLAMA_LLM_LIBRARY:rocm`
- `inference compute` com **`library=ROCm`**, **`gfx1201`**, **RX 9070 XT**, **~16 GiB** VRAM.

---

## Causa raiz (o que aconteceu neste projeto)

- O **`setup.ps1`** antigo só gravava no utilizador **`OLLAMA_FLASH_ATTENTION`** e **`OLLAMA_KEEP_ALIVE`** — **não** gravava `OLLAMA_LLM_LIBRARY=rocm` nem `ROCBLAS_TENSILE_LIBPATH`.
- Abrir o **Ollama pelo ícone** usa só o que está no **perfil Windows** → **sem `rocm` explícito** o descobrimento de GPU falhava / não alinhava com o HIP SDK → **CPU**.
- Um **`run.bat`** que **apagava** `ROCBLAS_TENSILE_LIBPATH` e overrides **antes** de subir o Ollama **piorava** o caso da **gfx1201** (kernels rocBLAS para RDNA 4 vêm muitas vezes do HIP SDK, não só do instalador do Ollama).

---

## O que foi feito no repositório (ficheiros)

| Ficheiro | Função |
|----------|--------|
| **`ollama_env.bat`** | Define `OLLAMA_LLM_LIBRARY=rocm`, flash attention, keep-alive, tenta `ROCBLAS_TENSILE_LIBPATH` para `ROCm\7.1` (e fallbacks), `HSA_OVERRIDE_GFX_VERSION=12.0.1` se não definido, remove `HIP_VISIBLE_DEVICES=-1`, opcional `AMD_GPU_INDEX` para iGPU+dedicada. |
| **`run.bat`** | `call ollama_env.bat`, mata `ollama.exe` / `ollama app.exe`, sobe o servidor via **`ollama_serve_wrapper.cmd`** (logs em `ollama_serve.log`, consola limpa), inicia `main.py`. |
| **`import.bat`** / **`run2.bat`** | Mesma ideia: `ollama_env.bat` + wrapper ao subir Ollama. |
| **`ollama_serve_wrapper.cmd`** | `ollama serve >> "%~dp0ollama_serve.log"` para não misturar `[GIN]` com o chat. |
| **`apply_ollama_rocm_user_env.ps1`** | Grava no **utilizador** (registo): `OLLAMA_LLM_LIBRARY`, `ROCBLAS_TENSILE_LIBPATH` se existir pasta, `HSA_OVERRIDE_GFX_VERSION`, remove `HIP_VISIBLE_DEVICES=-1` se existir. |
| **`setup.ps1`** | Atualizado para também persistir `OLLAMA_LLM_LIBRARY` e `ROCBLAS_TENSILE_LIBPATH` em novas instalações. |
| **`main.py`** | `OllamaEmbeddingsCompat` (menos avisos `invalid option` no Ollama 0.22+); `ollama ps` com `NO_COLOR` / strip ANSI. |

**Comando útil (reaplicar ambiente no perfil):**

```powershell
cd D:\Dev\dndIA
powershell -ExecutionPolicy Bypass -File .\apply_ollama_rocm_user_env.ps1
```

Depois: **fechar o Ollama por completo** (Quit na bandeja) e abrir de novo, ou **reiniciar o PC**.

---

## Variáveis importantes (resumo)

| Variável | Papel |
|----------|--------|
| **`OLLAMA_LLM_LIBRARY=rocm`** | Força o backend **ROCm** para inferência LLM na AMD. |
| **`ROCBLAS_TENSILE_LIBPATH`** | Aponta para `...\AMD\ROCm\<versão>\bin\rocblas\library` — **kernels tensile**; na **RX 9000** costuma ser **necessário** no Windows. |
| **`HSA_OVERRIDE_GFX_VERSION=12.0.1`** | **gfx1201** (9070 XT); se o ROCm já reconhecer nativamente tudo, podes experimentar remover (`AMD_SKIP_GFX_OVERRIDE=1` antes do `run.bat` ou apagar no registo). |
| **`HIP_VISIBLE_DEVICES=-1`** (antigo) | **Remover** — era workaround que **desligava** o HIP; impede ROCm. |
| **`AMD_GPU_INDEX`** | Se houver **iGPU + dedicada**, definir `0` ou `1` antes do `run.bat` para escolher o dispositivo (ver comentários no `ollama_env.bat`). |

---

## Verificação rápida

1. **`%LOCALAPPDATA%\Ollama\server.log`** — primeiras linhas após `ollama serve`: procurar **`OLLAMA_LLM_LIBRARY:rocm`** e **`inference compute`** com a tua placa.
2. **`python test_gpu_speed.py`** — com **jogo fechado**; segunda execução costuma ser mais estável (modelo já em VRAM).
3. **`ollama ps`** — durante geração, ver **PROCESSOR** (GPU vs CPU).

---

## Se “voltar tudo a errar” — checklist

1. Abrir **`server.log`** e ver se **`OLLAMA_LLM_LIBRARY`** voltou **vazio**.
2. Correr de novo **`apply_ollama_rocm_user_env.ps1`**.
3. Garantir que o **HIP SDK / ROCm** ainda está instalado e a pasta `rocblas\library` existe (ex.: `C:\Program Files\AMD\ROCm\7.1\bin\rocblas\library`).
4. Sempre que possível, iniciar pelo **`run.bat`** (mata processos antigos e sobe com `ollama_env.bat`).
5. **Não** voltar a pôr **`HIP_VISIBLE_DEVICES=-1`** no perfil se quiseres ROCm na dedicada.
6. Atualizar **drivers AMD** e **Ollama** após grandes mudanças no sistema.

---

## Notas de performance

- **Jogo + Ollama** na mesma GPU: **tok/s** descem muito; benchmarks só com GPU “livre”.
- **`NUM_CTX` grande** (ex.: 16384 no `main.py`) aumenta **KV** e **prefill** — mais lento por turno, mais capacidade de contexto.
- **14B vs 7B**: esperar **menos tok/s** no maior; trocar `MODEL` no ambiente ou no `run.bat` se precisares de velocidade.

---

## Documentos relacionados no repo

- **`PROBLEMA_GPU.md`** — histórico do problema (Vulkan, `ollama ps` a “mentir”, etc.). Este ficheiro é o **passo-a-passo da solução ROCm atual (2026)**.
- **`README.md`** — pode ainda mencionar workarounds antigos; em caso de dúvida, **este guia tem prioridade** para a stack ROCm + 9070 XT.

---

*Última alinhada com a solução aplicada na sessão de maio/2026 (Ollama 0.22.x, Windows, RX 9070 XT).*
