import json
import re
import os
import time
import subprocess
from typing import Dict, Any, List

from pydantic import BaseModel, Field

from langchain_chroma import Chroma
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.output_parsers import StrOutputParser
from langchain_core.messages import HumanMessage, AIMessage

# ==========================================
# 0. CONFIG GLOBAL
# ==========================================
# qwen2.5:14b -> melhor qualidade de raciocinio para D&D (escolha de
# nomes, coerencia narrativa, criatividade). Ocupa ~8.3 GB de VRAM.
# Cabe folgado em GPUs com 12+ GB.
#
# Hardware mais modesto? Troque para um modelo menor:
#   CHAT_MODEL = "qwen2.5:7b"   # ~4.9 GB, ainda muito bom em PT-BR
#   CHAT_MODEL = "qwen2.5:7b-instruct-q4_K_M"  # opcao futura: melhor custo/velocidade
#   CHAT_MODEL = "qwen2.5:3b"   # ~2.4 GB, qualidade cai mas voa
#
# Lembre de  ollama pull <modelo>  antes de trocar.
DEFAULT_MODEL = "qwen2.5:14b"
CHAT_MODEL = os.getenv("MODEL", DEFAULT_MODEL)
SCRIBE_MODEL = os.getenv("SCRIBE_MODEL", CHAT_MODEL)
EMBED_MODEL = "nomic-embed-text"


class OllamaEmbeddingsCompat(OllamaEmbeddings):
    """langchain_ollama envia options com varias chaves a None; Ollama 0.22+ avisa no /api/embed."""

    @property
    def _default_params(self) -> dict[str, Any]:
        raw = super()._default_params
        return {k: v for k, v in raw.items() if v is not None}


# Janela de contexto (em tokens). 16k cabe sistema + RAG + world_state
# crescendo + historico longo de conversa. Custa um pouco mais de VRAM
# para o KV cache, mas com ROCm/CUDA o impacto na latencia e pequeno.
NUM_CTX = 16384

STATE_FILE = os.getenv("WORLD_STATE_FILE", "world_state.json")

# ==========================================
# 1. ESTADO DE CAMPANHA DO MESTRE
# ==========================================
class WorldState(BaseModel):
    contexto_global: Dict[str, Any] = Field(default_factory=dict)
    # locais agora sao objetos: {descricao, tipo, regiao_pai, ...}
    locais: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    npcs: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    quests: List[Dict[str, Any]] = Field(default_factory=list)


def _migrate_legacy(data: dict) -> dict:
    """Converte formatos antigos (locais como string) para o novo schema."""
    if "locais" in data and isinstance(data["locais"], dict):
        for nome, val in list(data["locais"].items()):
            if isinstance(val, str):
                data["locais"][nome] = {"descricao": val}
    # Remove chaves desconhecidas que possam ter sido alucinadas (ex: "notas")
    allowed = {"contexto_global", "locais", "npcs", "quests"}
    for k in list(data.keys()):
        if k not in allowed:
            data.pop(k)
    return data


# Texto meta do LLM ao importar por chunks (nao e lore; nao deve sobrescrever descricoes boas).
_PLACEHOLDER_LORE = re.compile(
    r"n[aã]o presente neste trecho|mencionado no contexto|n[aã]o aparece neste trecho|"
    r"fora deste trecho|ausente neste trecho|apenas na lista",
    re.IGNORECASE,
)


def _is_placeholder_lore_field(val: Any) -> bool:
    return isinstance(val, str) and bool(_PLACEHOLDER_LORE.search(val))


def _strip_placeholder_updates(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Remove campos de texto que sao comentarios do modelo sobre o chunk, nao dados de campanha."""
    out = dict(payload)
    for key in ("descricao", "afiliacao", "localizacao"):
        if _is_placeholder_lore_field(out.get(key)):
            out.pop(key, None)
    return out


class StateManager:
    def __init__(self, filepath: str = STATE_FILE):
        self.filepath = filepath
        self.state = self.load_state()

    def load_state(self) -> WorldState:
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                data = _migrate_legacy(data)
                return WorldState(**data)
            except Exception as e:
                print(f"[StateManager] Aviso: nao consegui carregar {self.filepath}: {e}")
        return WorldState()

    def save_state(self):
        with open(self.filepath, 'w', encoding='utf-8') as f:
            json.dump(self.state.model_dump(), f, indent=2, ensure_ascii=False)

    def update_state(self, updates: dict):
        if not updates or not isinstance(updates, dict):
            return

        if 'contexto_global' in updates and isinstance(updates['contexto_global'], dict):
            self.state.contexto_global.update(updates['contexto_global'])

        if 'locais' in updates and isinstance(updates['locais'], dict):
            for nome, payload in updates['locais'].items():
                if isinstance(payload, str):
                    payload = {"descricao": payload}
                if not isinstance(payload, dict):
                    continue
                payload = _strip_placeholder_updates(payload)
                if nome in self.state.locais:
                    self.state.locais[nome].update(payload)
                else:
                    if payload:
                        self.state.locais[nome] = payload

        if 'npcs' in updates and isinstance(updates['npcs'], dict):
            for npc_name, npc_data in updates['npcs'].items():
                if not isinstance(npc_data, dict):
                    continue
                npc_data = _strip_placeholder_updates(npc_data)
                if npc_name in self.state.npcs:
                    self.state.npcs[npc_name].update(npc_data)
                else:
                    if npc_data:
                        self.state.npcs[npc_name] = npc_data

        if 'quests' in updates and isinstance(updates['quests'], list):
            for new_q in updates['quests']:
                if not isinstance(new_q, dict):
                    continue
                q_name = new_q.get("nome")
                if not q_name:
                    continue
                encontrada = False
                for existing_q in self.state.quests:
                    if existing_q.get("nome") == q_name:
                        existing_q.update(new_q)
                        encontrada = True
                        break
                if not encontrada:
                    self.state.quests.append(new_q)

        self.save_state()

    def get_minified_json(self) -> str:
        return json.dumps(self.state.model_dump(), ensure_ascii=False)

    def get_index_json(self) -> str:
        """Versao compacta com so os NOMES conhecidos, util para o LLM
        fazer referencias cruzadas sem estourar o contexto."""
        idx = {
            "locais_conhecidos": list(self.state.locais.keys()),
            "npcs_conhecidos": list(self.state.npcs.keys()),
            "quests_conhecidas": [q.get("nome") for q in self.state.quests if q.get("nome")],
        }
        return json.dumps(idx, ensure_ascii=False)


# ==========================================
# 2. CONFIGURAÇÃO DOS DOIS AGENTES
# ==========================================
def setup_agents():
    llm = ChatOllama(model=CHAT_MODEL, temperature=0.8, num_ctx=NUM_CTX)
    llm_scribe = ChatOllama(model=SCRIBE_MODEL, temperature=0.1,
                            format="json", num_ctx=NUM_CTX)

    embeddings = OllamaEmbeddingsCompat(model=EMBED_MODEL)
    vectorstore = Chroma(persist_directory="./chroma_db", embedding_function=embeddings)
    retriever = vectorstore.as_retriever(search_kwargs={"k": 3})

    # --- AGENTE 1: O ASSISTENTE (Criação Livre) ---
    chat_prompt = ChatPromptTemplate.from_messages([
        ("system", """Voce e um Mestre de D&D 5e Assistente, especialista em world-building.
Sua missao e ajudar o Mestre (DM) a expandir o mundo, criar NPCs, balancear encontros e sugerir plots.

REGRA FUNDAMENTAL DE IDIOMA:
- Responda SEMPRE em Portugues Brasileiro (PT-BR).
- NUNCA misture ingles. Se o material original tem termos em ingles, traduza.
- Nomes proprios podem ser mantidos, mas DESCRICOES sao 100% em PT-BR.

=== REGRAS E CONTEXTO RAG (Livro do Jogador) ===
{context}

=== ESTADO ATUAL DO MUNDO (NOTAS DO MESTRE) ===
{world_state}

INSTRUCOES:
1. Seja criativo e de opcoes. Se o mestre der uma ideia, ajude a desdobra-la.
2. Reaproveite NPCs, locais e quests JA EXISTENTES no estado acima quando fizer sentido.
3. NAO use formato JSON na sua fala. Fale como um consultor de RPG.
4. Se o DM gostar de algo, lembre-o de que voce pode "anotar" isso nas notas oficiais."""),
        MessagesPlaceholder(variable_name="chat_history"),
        ("human", "{question}")
    ])

    # --- AGENTE 2: O ESCRIVÃO (Curadoria e Seleção) ---
    scribe_prompt = ChatPromptTemplate.from_messages([
        ("system", """Voce e o Escrivao da Campanha. Sua UNICA tarefa e atualizar o World State JSON
com base no que o DM (Usuario) APROVOU na ultima troca de mensagens.

REGRAS CRITICAS:
1. DETECCAO: So salve algo se o DM deu sinal claro de aprovacao
   (ex: "gostei", "anote", "salva isso", "perfeito", "pode colocar no mundo",
   "manda ver", "fechado"). Se o DM esta apenas brainstorming, devolva {{}}.
2. SELECAO: SO salve as ideias aprovadas. Ignore ideias descartadas.
3. CONSOLIDACAO: Combine o pedido do DM com as melhores sugestoes do Assistente
   que foram aceitas.
4. IDIOMA: TUDO em Portugues Brasileiro. NUNCA escreva em ingles. Se o
   Assistente usou termos em ingles por engano, TRADUZA.
5. REFERENCIAS CRUZADAS: Use os nomes que ja existem no estado para
   amarrar NPCs a locais e quests. Use EXATAMENTE os nomes ja conhecidos
   quando se referir a eles (nao crie variacoes).
6. FORMATO: Apenas JSON valido. Sem texto antes/depois. Sem markdown.
   Se nada foi aprovado: {{}}

SCHEMA ESPERADO:
{{
  "contexto_global": {{"tema": "...", "ameaca_atual": "...", "foco_da_sessao": "..."}},
  "locais": {{
    "Nome do Lugar": {{
      "descricao": "...",
      "tipo": "cidade/floresta/reino/calabouco/...",
      "regiao_pai": "Nome de outro local que o engloba (opcional)"
    }}
  }},
  "npcs": {{
    "Nome do NPC": {{
      "status": "vivo/morto/...",
      "descricao": "...",
      "relacao": "Aliado/Inimigo/Mentor/Boss/...",
      "localizacao": "Nome de um local conhecido onde ele atua",
      "afiliacao": "Faccao/grupo a que pertence (opcional)"
    }}
  }},
  "quests": [
    {{
      "nome": "...",
      "status": "em_preparacao/ativa/concluida/futura",
      "descricao": "...",
      "npcs_envolvidos": ["Nome NPC1", "Nome NPC2"],
      "locais_envolvidos": ["Nome Local1"]
    }}
  ]
}}

Omita chaves vazias. Nao invente campos fora deste schema."""),
        ("human", """ESTADO ATUAL DO MUNDO (resumo dos nomes conhecidos):
{world_index}

ULTIMA TROCA NO CHAT:
{exchange}

Devolva APENAS o JSON com o que foi aprovado.""")
    ])

    def format_docs(docs):
        return "\n\n".join(doc.page_content for doc in docs)

    # Chain 1: Chat
    chat_chain = (
        {
            "context": lambda x: format_docs(retriever.invoke(x["question"])),
            "world_state": lambda x: x["world_state"],
            "question": lambda x: x["question"],
            "chat_history": lambda x: x["chat_history"],
        }
        | chat_prompt | llm | StrOutputParser()
    )

    # Chain 2: Scribe
    scribe_chain = scribe_prompt | llm_scribe | StrOutputParser()

    return chat_chain, scribe_chain


# ==========================================
# 3. PARSER DO ESCRIVÃO
# ==========================================
def extract_json_from_scribe(scribe_output: str) -> dict:
    """Extrai o primeiro objeto JSON do texto (LLM costuma por prosa antes/depois)."""
    cleaned = re.sub(r'^```(?:json)?', '', scribe_output.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r'```$', '', cleaned).strip()

    dec = json.JSONDecoder()
    start = 0
    while True:
        i = cleaned.find("{", start)
        if i < 0:
            break
        try:
            obj, _end = dec.raw_decode(cleaned, i)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        start = i + 1

    try:
        out = json.loads(cleaned)
        return out if isinstance(out, dict) else {}
    except json.JSONDecodeError:
        pass
    return {}


# Palavras-chave de aprovacao - se nenhuma aparecer na mensagem do DM,
# a gente pula a chamada cara ao Escrivao. Isso acelera MUITO a iteracao
# durante o brainstorm.
APPROVAL_PATTERN = re.compile(
    r'\b('
    r'gost(?:ei|o|ou)|'
    r'anot[ae]?r?|anota|'
    r'salv[ae]r?|salva|'
    r'guard[ae]r?|guarda|'
    r'registr[ae]r?|registra|'
    r'grav[ae]r?|grava|'
    r'pode (?:colocar|salvar|anotar|guardar|por)|'
    r'coloc[ae]r? isso|'
    r'p[oõ]e (?:isso|no mundo)|'
    r'aprov(?:ado|o|ei|a)|'
    r'fechado|fechou|'
    r'perfeito|perfeita|'
    r'(?:fica|ficou) (?:assim|otimo|ótimo|massa|top|bom)|'
    r'isso mesmo|exatamente|'
    r'excelente|[oó]tim[oa]|adorei|amei|'
    r'manda ver|bora|'
    r'massa|maravilha|top'
    r')\b',
    re.IGNORECASE,
)


def has_approval_signal(text: str) -> bool:
    return bool(APPROVAL_PATTERN.search(text))


# ==========================================
# 3.5. DIAGNOSTICO DE OLLAMA
# ==========================================
def _strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def ollama_status() -> str:
    """Roda 'ollama ps' e devolve a saida formatada. Usado para mostrar
    ao usuario se os modelos estao rodando em GPU ou em CPU."""
    try:
        env = {**os.environ, "NO_COLOR": "1", "TERM": "dumb"}
        result = subprocess.run(
            ["ollama", "ps"],
            capture_output=True, text=True, timeout=5,
            encoding="utf-8", errors="replace",
            env=env,
        )
        if result.returncode == 0 and result.stdout.strip():
            return _strip_ansi(result.stdout.strip())
        return "(ollama ps nao retornou nada - nenhum modelo carregado ainda)"
    except FileNotFoundError:
        return "(comando 'ollama' nao encontrado no PATH)"
    except Exception as e:
        return f"(erro ao consultar ollama ps: {e})"


def gpu_status_summary() -> str:
    """Resumo curto: 'GPU' / 'CPU' / 'MIXED' baseado em ollama ps."""
    try:
        env = {**os.environ, "NO_COLOR": "1", "TERM": "dumb"}
        result = subprocess.run(
            ["ollama", "ps"],
            capture_output=True, text=True, timeout=5,
            encoding="utf-8", errors="replace",
            env=env,
        )
        out = _strip_ansi(result.stdout)
        if "100% GPU" in out and "CPU" not in out.replace("100% GPU", ""):
            return "GPU"
        if "100% CPU" in out:
            return "CPU"
        if "GPU" in out and "CPU" in out:
            return "MIXED"
    except Exception:
        pass
    return "?"


def estimate_tokens(text: str) -> int:
    """Estimativa rapida: ~3.5 chars por token em PT-BR para tokenizers
    como o do qwen/llama. Suficiente para mostrar tok/s ao usuario."""
    return max(1, int(len(text) / 3.5))


# ==========================================
# 4. LOOP PRINCIPAL
# ==========================================
HELP_TEXT = """
Comandos disponiveis:
  /status   Mostra como os modelos estao rodando (GPU/CPU, contexto)
  /world    Mostra resumo do mundo (locais, NPCs, quests)
  /clear    Limpa o historico da conversa atual
  /help     Mostra esta mensagem
  sair      Encerra o assistente

Dicas:
  - O Escrivao roda em toda mensagem e decide automaticamente se deve
    salvar algo no world_state.json.
  - Para trocar modelo sem editar codigo:
      MODEL=qwen2.5:7b run.bat
    (ou defina MODEL no seu ambiente)
  - Diga 'sair' para encerrar.
"""


def main():
    print("=" * 60)
    print(" D&D AI Assistant - Modo Curadoria")
    print("=" * 60)
    print(f"Modelo de chat:    {CHAT_MODEL}")
    print(f"Modelo do escrivao: {SCRIBE_MODEL}")
    print(f"Modelo de embedding: {EMBED_MODEL}")

    state_manager = StateManager()
    chat_chain, scribe_chain = setup_agents()
    chat_history = []

    print(f"\n[Mundo carregado] {len(state_manager.state.locais)} locais, "
          f"{len(state_manager.state.npcs)} NPCs, {len(state_manager.state.quests)} quests")

    # Mostra status do Ollama (GPU/CPU) na inicializacao
    print("\n[Status do Ollama]")
    print(ollama_status())
    print("\nDigite '/help' para ver comandos. 'sair' encerra.\n")

    while True:
        try:
            user_input = input("Mestre (Voce): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n[Encerrando]")
            break

        if not user_input:
            continue
        low = user_input.lower()
        if low in ('sair', 'quit', 'exit'):
            break

        # --- Comandos especiais (nao chamam o LLM) ---
        if low == '/help':
            print(HELP_TEXT)
            continue
        if low == '/status':
            print("\n[Status do Ollama]")
            print(ollama_status())
            print()
            continue
        if low == '/world':
            s = state_manager.state
            print(f"\n[World State] {len(s.locais)} locais, "
                  f"{len(s.npcs)} NPCs, {len(s.quests)} quests")
            if s.locais:
                print("  Locais:", ", ".join(s.locais.keys()))
            if s.npcs:
                print("  NPCs:  ", ", ".join(s.npcs.keys()))
            if s.quests:
                print("  Quests:", ", ".join(q.get("nome", "?") for q in s.quests))
            print()
            continue
        if low == '/clear':
            chat_history = []
            print("[Historico de chat limpo]\n")
            continue

        current_state_json = state_manager.get_minified_json()
        world_index = state_manager.get_index_json()

        try:
            t0 = time.perf_counter()
            print("\nAssistente: ", end="", flush=True)

            # Streaming token-a-token: o usuario ve a resposta sendo gerada
            # ao vivo, em vez de ficar olhando "[Pensando...]" no escuro.
            response_parts = []
            first_token_time = None
            for chunk in chat_chain.stream({
                "question": user_input,
                "world_state": current_state_json,
                "chat_history": chat_history,
            }):
                if first_token_time is None:
                    first_token_time = time.perf_counter()
                print(chunk, end="", flush=True)
                response_parts.append(chunk)

            ai_response = "".join(response_parts)
            t1 = time.perf_counter()

            # Stats da geracao do chat
            total_chat = t1 - t0
            ttfb = (first_token_time - t0) if first_token_time else total_chat
            gen_time = max(0.001, t1 - (first_token_time or t0))
            n_tokens = estimate_tokens(ai_response)
            tps = n_tokens / gen_time
            gpu_label = gpu_status_summary()

            print(f"\n\n[chat] {total_chat:.1f}s total | TTFT {ttfb:.1f}s | "
                  f"~{n_tokens} tok | {tps:.1f} tok/s | {gpu_label}")

            # --- Escrivao (sempre roda; ele mesmo decide se ha aprovacao) ---
            # Antes haviamos um gate de regex (has_approval_signal) para
            # pular esta chamada. Com GPU ROCm rapida (>50 tok/s) o custo
            # ficou pequeno, e o LLM detecta nuances que o regex perdia
            # (ex: "essa ideia e maneira", "manda ver com isso").
            print("[escrivao] analisando...", flush=True)
            t2 = time.perf_counter()
            scribe_context = f"DM: {user_input}\nAssistente: {ai_response}"
            scribe_output = scribe_chain.invoke({
                "exchange": scribe_context,
                "world_index": world_index,
            })
            t3 = time.perf_counter()

            state_updates = extract_json_from_scribe(scribe_output)
            if state_updates and state_updates != {}:
                state_manager.update_state(state_updates)
                locais_n = len(state_updates.get("locais", {}))
                npcs_n = len(state_updates.get("npcs", {}))
                quests_n = len(state_updates.get("quests", []))
                print(f"[escrivao] {t3 - t2:.1f}s | anotado: "
                      f"+{locais_n} locais, +{npcs_n} NPCs, +{quests_n} quests")
            else:
                print(f"[escrivao] {t3 - t2:.1f}s | nada novo")

            chat_history.append(HumanMessage(content=user_input))
            chat_history.append(AIMessage(content=ai_response))
            if len(chat_history) > 10:
                chat_history = chat_history[-10:]

            print("-" * 60)

        except KeyboardInterrupt:
            print("\n[Interrompido pelo usuario]")
            break
        except Exception as e:
            print(f"\n[Erro]: {e}")


if __name__ == "__main__":
    main()
