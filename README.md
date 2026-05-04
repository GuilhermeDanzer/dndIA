# D&D AI Assistant

Assistente de Mestre para D&D 5e que roda **100% localmente** com [Ollama](https://ollama.com).
Tem dois agentes: um **Assistente** criativo (conversa com você sobre o mundo) e um
**Escrivão** que detecta o que você aprovou e salva automaticamente no `world_state.json`.

Usa RAG sobre o **Livro do Jogador** (PDF incluso) via ChromaDB.

---

## Instalacao (Windows) — UM comando

1. Extraia o projeto numa pasta qualquer.
2. Da um duplo clique em **`setup.bat`** (ou rode no terminal).

Esse script faz tudo automaticamente:

- Instala o Python 3.11 (se nao tiver) via `winget`
- Instala o Ollama (se nao tiver) via `winget` ou baixando o instalador
- Cria um virtualenv `.venv` e instala as dependencias do `requirements.txt`
- Inicia o servico do Ollama
- Baixa os modelos: `qwen2.5:14b` (~8.3 GB, excelente em PT-BR e
  world-building) e `nomic-embed-text` (~270 MB)
- Processa o PDF do Livro do Jogador e popula o ChromaDB

> Tempo estimado na primeira vez: **15–40 min**, dependendo da internet e da maquina.
> Os downloads de modelos sao a parte mais demorada.

## Como usar

Apos o setup, basta rodar:

```
run.bat
```

Vai abrir um chat no terminal. Converse com o assistente em PT-BR.
Quando gostar de uma ideia, diga coisas como **"gostei disso"**, **"anote isso"**,
**"pode salvar"** — o Escrivao vai gravar no `world_state.json`.

Digite `sair` para encerrar.

## Importar lore de arquivos de texto

Se voce ja tem a historia da campanha escrita em arquivos `.txt` ou `.md`
e quer popular o `world_state.json` automaticamente, use o `import.bat`.

```
import.bat lore\historia.txt              REM um arquivo
import.bat lore\                           REM pasta inteira (recursivo)
import.bat --dry-run lore\historia.txt     REM so visualiza, nao salva
import.bat --reset lore\                   REM zera o world_state antes
import.bat --passes 2 lore\                REM faz 2 passadas para amarrar refs
```

### Como o LLM faz "os arquivos conversarem entre si"

A cada arquivo (e a cada chunk de arquivos longos), o `import_lore.py`
envia para o LLM um **indice do estado atual**: a lista dos nomes de
locais, NPCs e quests ja conhecidos. O LLM e instruido a **reusar
esses nomes exatos** ao preencher campos como:

- `npcs[X].localizacao` -> nome de um local conhecido
- `quests[X].npcs_envolvidos` -> lista de NPCs
- `quests[X].locais_envolvidos` -> lista de locais
- `locais[X].regiao_pai` -> outro local que engloba este

Por isso o script tambem **reordena automaticamente** os arquivos:
processa primeiro os que parecem ser de locais (nomes como `lugares.txt`,
`mapa.md`, `regioes.txt`), depois NPCs, depois quests. Isso garante que,
quando o LLM chega no arquivo de NPCs, ele ja tem os locais no indice
para amarrar `localizacao`. Use `--no-sort` se quiser controlar a ordem
manualmente.

### Passada dupla (`--passes 2`)

Em campanhas com muita interconexao, vale a pena rodar com `--passes 2`:
a segunda passada reprocessa todos os arquivos com o estado JA POPULADO,
o que ajuda o LLM a fechar referencias cruzadas que ficaram faltando na
primeira (ex: um NPC que so foi descrito no arquivo de quests).

### Schema final

```json
{
  "contexto_global": {"tema": "...", "ameaca_atual": "...", "foco_da_sessao": "..."},
  "locais": {
    "Forja de Aços": {
      "descricao": "...",
      "tipo": "cidade",
      "regiao_pai": "A Teocracia"
    }
  },
  "npcs": {
    "Ryze": {
      "status": "vivo",
      "descricao": "...",
      "relacao": "Mentor",
      "localizacao": "Forja de Aços",
      "afiliacao": "Mago Rúnico independente"
    }
  },
  "quests": [
    {
      "nome": "O Culto dos Cristais Negros",
      "status": "em_preparacao",
      "descricao": "...",
      "npcs_envolvidos": ["Ryze"],
      "locais_envolvidos": ["A Teocracia"]
    }
  ]
}
```

Itens com mesmo nome sao **consolidados** (campos faltantes sao
preenchidos, existentes sao atualizados) - voce pode rodar varias vezes
sem duplicar.

> Dica: rode primeiro com `--dry-run` para conferir a extracao antes
> de gravar. Se quiser experimentar outro modelo:
> `python import_lore.py --model gemma2:9b lore\`

## Requisitos minimos

- Windows 10/11 (64-bit)
- ~10 GB de espaco livre (modelos + dependencias)
- 12+ GB de VRAM (GPU) recomendado para rodar `qwen2.5:14b` rapido.
  Funciona bem em RTX 3060 12GB, RTX 4070+, RX 7800 XT+, RX 9070+
  e qualquer placa com >=12 GB.
  - Com VRAM menor, troque para um modelo mais leve editando
    as constantes `CHAT_MODEL` e `SCRIBE_MODEL` no topo do `main.py`:
    `qwen2.5:7b` (~5 GB VRAM) ou `qwen2.5:3b` (~2.5 GB VRAM, fica rapido
    ate em CPU). Lembre de rodar `ollama pull <modelo>` antes.
- 32 GB de RAM (sistema) recomendado.
- GPU NVIDIA ajuda muito, mas nao e obrigatorio (Ollama usa CPU como fallback)

## Estrutura do projeto

```
.
├── main.py                  # Loop principal do assistente
├── ingest.py                # Popula o ChromaDB com o PDF
├── import_lore.py           # Converte .txt/.md em world_state.json
├── requirements.txt         # Dependencias Python
├── setup.bat / setup.ps1    # Instalador automatico
├── run.bat                  # Inicia o assistente
├── import.bat               # Wrapper para import_lore.py
├── world_state.json         # Estado da campanha (NPCs, locais, quests)
├── chroma_db/               # Base vetorial (gerada pelo ingest.py)
└── dd-5e-livro-do-jogador-...pdf
```

## Problemas comuns

**"Python nao encontrado" mesmo apos instalar:** Feche e reabra o terminal
(ou faca logoff/logon). O PATH so e atualizado em sessoes novas.

**`ollama serve` falha com "address already in use":** O Ollama ja esta rodando,
pode ignorar.

**Respostas muito lentas:** Troque o modelo nas constantes `CHAT_MODEL`
e `SCRIBE_MODEL` no topo do `main.py` para algo menor como `qwen2.5:3b`
ou `llama3.2:3b`. Lembre de `ollama pull <modelo>` antes.

**LLM misturando portugues e ingles:** O default e `qwen2.5:7b`, que e
forte em PT-BR. Se voce trocou para outro modelo e ele esta misturando,
volte para `qwen2.5:7b` ou tente `gemma2:9b` (~5.4 GB).

**Inferencia muito lenta / `ollama ps` mostra `100% CPU`:** A GPU nao
esta sendo usada. Causa comum em placas AMD modernas (RX 7000/9000 series)
no Windows: o backend ROCm do Ollama falha em inicializar para RDNA 3/4
e ele cai silenciosamente para CPU.

CUIDADO: o `ollama ps` pode mentir. Mesmo mostrando `100% GPU`, pode
estar em CPU - aquele numero so reflete alocacao de VRAM, nao compute.
Verificacao confiavel e pelos logs em `%LOCALAPPDATA%\Ollama\server.log`,
procure por `offloaded X/Y layers to GPU` e por qual backend foi
carregado (`load_backend: loaded Vulkan backend` vs `loaded CPU backend`).

A solucao e forcar o backend Vulkan via variaveis de ambiente:

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_VULKAN", "1", "User")
[Environment]::SetEnvironmentVariable("HIP_VISIBLE_DEVICES", "-1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_FLASH_ATTENTION", "1", "User")
```

E **desabilitar o tray app do Ollama** (que sobe um servidor sem essas
variaveis):

```powershell
$lnk = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\Ollama.lnk"
Move-Item $lnk "$lnk.disabled"
# Mate processos atuais:
Get-Process ollama* | Stop-Process -Force
```

O `run.bat` e `import.bat` deste projeto ja sobem o `ollama serve`
sob demanda com as variaveis corretas, entao basta rodar eles.

**Performance esperada (placas AMD):**

- RX 7900 XTX / 9070 XT via Vulkan + qwen2.5:7b Q4: 10-25 tok/s
- RX 7900 XTX / 9070 XT via ROCm (quando funciona): 30-50 tok/s
- NVIDIA RTX 4070+ via CUDA: 50-80+ tok/s

O Vulkan no AMD Windows e mais lento que ROCm/CUDA mas e estavel.
Se voce conseguir 10-20 tok/s, e o esperado para o estado atual da
ferramenta. Se quiser mais velocidade, tente um modelo menor:
`qwen2.5:7b` em Q3 (`ollama pull qwen2.5:7b-instruct-q3_K_M`) e
trocar `CHAT_MODEL` no `main.py`.

**Reprocessar o PDF:** Apague a pasta `chroma_db/` e rode `python ingest.py`
(com o venv ativo: `.venv\Scripts\activate`).

## Linux / macOS

O setup automatico e Windows-only. Em outros sistemas, faca manualmente:

```bash
# 1. Ollama
curl -fsSL https://ollama.com/install.sh | sh
ollama pull llama3
ollama pull nomic-embed-text

# 2. Python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Ingestao + execucao
python ingest.py
python main.py
```
