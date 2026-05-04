"""
Importa arquivos de texto narrativos (.txt / .md) e converte automaticamente
para a estrutura do world_state.json usando o LLM local (Ollama).

Uso:
    python import_lore.py arquivo.txt
    python import_lore.py pasta_com_lore/        # processa todos os .txt/.md
    python import_lore.py arq1.txt arq2.md ...

Flags opcionais:
    --dry-run        Mostra o JSON extraido SEM salvar no world_state.
    --model NOME     Usa outro modelo do Ollama (default: qwen2.5:7b).
    --reset          Apaga o world_state.json antes de comecar.
    --no-sort        NAO reordena arquivos. Por default, o script tenta
                     processar locais > NPCs > quests, baseado no nome,
                     para maximizar referencias cruzadas.
    --passes N       Numero de passadas (default: 1). Com 2, o script
                     reprocessa todos os arquivos uma segunda vez agora
                     que o estado esta cheio - excelente para amarrar
                     referencias cruzadas que o LLM perdeu na primeira.
    --state-file F   JSON de campanha (default: env WORLD_STATE_FILE ou
                     world_state.json). O main.py usa o mesmo env.
    --verbose, -v    Quando um chunk nao gera JSON util, mostra inicio da
                     resposta bruta (parse falhou ou modelo devolveu {{}}).

Funcionamento:
- Cada arquivo e processado pelo LLM com o ESTADO ATUAL como contexto,
  para que ele use os nomes ja conhecidos (locais, NPCs, quests) ao
  fazer referencias cruzadas.
- O resultado e mesclado no world_state.json. Itens com mesmo nome sao
  consolidados (campos faltantes do JSON existente sao preenchidos pelos
  novos, e vice-versa).
- Textos longos sao quebrados em pedacos com sobreposicao automatica.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from main import StateManager, extract_json_from_scribe


EXTRACTOR_SYSTEM = """Voce extrai dados de campanha de D&D para um JSON fixo.

FONTE UNICA (obrigatorio):
- Tudo que for salvo em "locais", "npcs" e "quests" DEVE vir de nomes ou
  titulos que aparecem LITERALMENTE no bloco de texto entre as linhas
  --- do usuario (copie a grafia do texto para as chaves dos objetos).
- E PROIBIDO inventar lugares, NPCs ou missoes genericas (ex: "Ruinas
  Antigas", "Reino do Leste", "Aldorin") se essas palavras NAO estiverem
  no trecho.
- E PROIBIDO copiar exemplos deste prompt, placeholders do schema, ou
  nomes de outras obras; so o texto do usuario importa.

ESTADO ATUAL (lista JSON abaixo no human):
- Serve APENAS para: se um nome JA consta nessa lista E o mesmo nome
  aparecer no trecho, use a mesma grafia.
- NAO use a lista como inspiracao para criar conteudo novo. Lista vazia
  ou cheia: nunca crie entradas so para "combinar" com ela.
- Se um nome consta na lista mas NAO aparece no trecho entre ---, NAO
  inclua esse NPC/local/quest neste JSON (nem com descricao explicando
  que falta no trecho). O import junta chunks depois: silencio neste
  chunk preserva a informacao ja extraida antes.

TIPOS DE TRECHO:
- Narrativa com nomes proprios (cidades, NPCs): extraia para locais/npcs/quests.
- So mecanicas / regras / numeros / DCs sem narrar lugares: coloque um
  resumo fiel em "contexto_global" (pode usar chaves curtas em PT, ex.
  regra_morte, regra_limit_break). Omita locais/npcs/quests se o trecho
  nao nomear nenhum.

IDIOMA: PT-BR nas descricoes. Mantenha nomes proprios do autor como no texto.

PADROES (so para entradas que o texto justificar):
- NPC sem status no texto -> "vivo"
- Quest sem status -> "em_preparacao"
- relacao: so se o texto der pistas claras; senao "Neutro" ou omita.

SAIDA: so JSON valido, sem markdown. Chaves vazias omitidas. Se o trecho
nao tiver nada mapeavel: {{}} ou so "contexto_global".

FORMATO (chaves de locais/npcs = nomes EXATOS do texto, nao placeholders):
{{
  "contexto_global": {{ "tema": "...", "ameaca_atual": "...", "foco_da_sessao": "..." }},
  "locais": {{ "NomeCopiadoDoTexto": {{
      "descricao": "...",
      "tipo": "cidade/reino/floresta/calabouco/regiao/outro",
      "regiao_pai": "opcional, so se outro nome de local do MESMO trecho"
  }} }},
  "npcs": {{ "NomeCopiadoDoTexto": {{
      "status": "vivo",
      "descricao": "...",
      "relacao": "Neutro",
      "localizacao": "nome de local que apareca no mesmo trecho",
      "afiliacao": "opcional"
  }} }},
  "quests": [
    {{ "nome": "...", "status": "em_preparacao", "descricao": "...",
       "npcs_envolvidos": [], "locais_envolvidos": [] }}
  ]
}}"""


HUMAN_TEMPLATE = """ESTADO ATUAL (lista ja salva; NAO invente nada baseado nisto):
{world_index}

TEXTO (unica fonte para locais/npcs/quests; leia antes de escrever JSON):
---
{texto}
---

JSON em PT-BR. locais/npcs/quests: somente nomes que aparecem no texto acima.
Se o trecho for so regras, use contexto_global e omita o resto."""


def build_extractor(model_name: str):
    llm = ChatOllama(
        model=model_name,
        temperature=0.15,
        num_ctx=8192,
        format="json",
    )
    prompt = ChatPromptTemplate.from_messages([
        ("system", EXTRACTOR_SYSTEM),
        ("human", HUMAN_TEMPLATE),
    ])
    return prompt | llm | StrOutputParser()


def collect_files(paths):
    files = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            for ext in ("*.txt", "*.md"):
                files.extend(sorted(path.rglob(ext)))
        elif path.is_file():
            files.append(path)
        else:
            print(f"[aviso] '{p}' nao encontrado, ignorando.")
    seen = set()
    unique = []
    for f in files:
        key = f.resolve()
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


def smart_sort(files):
    """Heuristica: processa primeiro arquivos que parecem ser de LOCAIS,
    depois NPCs, depois QUESTS. Isso maximiza as referencias cruzadas
    porque NPCs podem se referir a locais ja conhecidos, e quests
    podem se referir a ambos."""
    def priority(p: Path) -> int:
        name = p.stem.lower()
        if any(k in name for k in ("local", "lugar", "regiao", "regiões", "mapa", "mundo", "geografia")):
            return 0
        if any(k in name for k in ("contexto", "tema", "intro", "lore", "background")):
            return 0
        if any(k in name for k in ("npc", "personagem", "character", "faccao", "faccoes")):
            return 1
        if any(k in name for k in ("quest", "missao", "missoes", "arco", "aventura")):
            return 2
        return 1
    return sorted(files, key=lambda p: (priority(p), p.name.lower()))


def chunk_text(text: str, size: int = 6000, overlap: int = 400):
    if len(text) <= size:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


def summarize_updates(updates: dict) -> str:
    if not updates:
        return "(nada)"
    parts = []
    if "contexto_global" in updates:
        parts.append(f"contexto({len(updates['contexto_global'])})")
    if "locais" in updates:
        parts.append(f"{len(updates['locais'])} locais")
    if "npcs" in updates:
        parts.append(f"{len(updates['npcs'])} NPCs")
    if "quests" in updates:
        parts.append(f"{len(updates['quests'])} quests")
    return ", ".join(parts) or "(nada)"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Importa textos narrativos para o world_state.json",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("paths", nargs="+", help="Arquivos .txt/.md ou pastas")
    parser.add_argument("--dry-run", action="store_true",
                        help="Mostra o JSON extraido sem salvar")
    parser.add_argument("--model", default="qwen2.5:7b",
                        help="Modelo do Ollama (default: qwen2.5:7b)")
    parser.add_argument("--reset", action="store_true",
                        help="Apaga o world_state.json antes de processar")
    parser.add_argument("--no-sort", action="store_true",
                        help="Nao reordena arquivos por tipo")
    parser.add_argument("--passes", type=int, default=1,
                        help="Numero de passadas (default: 1)")
    _def_state = os.environ.get("WORLD_STATE_FILE", "world_state.json")
    parser.add_argument(
        "--state-file",
        default=_def_state,
        metavar="F.json",
        help="Ficheiro world state (default: env WORLD_STATE_FILE ou world_state.json)",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Se nada for extraido num chunk, mostra trecho da resposta bruta do modelo",
    )
    return parser.parse_args()


def process_files(files, extractor, state_manager, args, pass_num=1):
    counts = {"contexto_global": 0, "locais": 0, "npcs": 0, "quests": 0}

    for f in files:
        print(f"\n=== [{pass_num}] {f} ===")
        try:
            texto = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            texto = f.read_text(encoding="latin-1")

        if not texto.strip():
            nbytes = f.stat().st_size if f.is_file() else 0
            print(f"  (vazio no disco, pulando — {nbytes} bytes em {f.name})")
            print("  Dica: guarde o ficheiro no editor (Ctrl+S) antes de importar.")
            continue

        chunks = chunk_text(texto)
        if len(chunks) > 1:
            print(f"  Texto longo ({len(texto)} chars) -> {len(chunks)} pedacos")

        for i, chunk in enumerate(chunks, 1):
            label = f"  [{i}/{len(chunks)}]" if len(chunks) > 1 else "  "
            print(f"{label} extraindo...", end=" ", flush=True)

            world_index = state_manager.get_index_json()

            try:
                raw = extractor.invoke({
                    "texto": chunk,
                    "world_index": world_index,
                })
            except Exception as e:
                print(f"ERRO: {e}")
                continue

            updates = extract_json_from_scribe(raw)
            if not updates:
                print("(nada extraido)")
                if args.verbose and raw and str(raw).strip():
                    prev = str(raw).strip()[:1200]
                    print(f"  [verbose] resposta ({len(raw)} chars), inicio:\n{prev}")
                elif not args.verbose:
                    print("  (dica: --verbose para ver o JSON bruto se o modelo respondeu algo)")
                continue

            print(f"-> {summarize_updates(updates)}")

            if args.dry_run:
                print(json.dumps(updates, ensure_ascii=False, indent=2))
            else:
                state_manager.update_state(updates)

            for key in counts:
                if key in updates:
                    counts[key] += (
                        len(updates[key]) if isinstance(updates[key], (dict, list)) else 1
                    )
    return counts


def main():
    args = parse_args()

    files = collect_files(args.paths)
    if not files:
        print("Nenhum arquivo .txt ou .md encontrado.")
        sys.exit(1)

    if not args.no_sort:
        files = smart_sort(files)
        print("Ordem de processamento (locais > NPCs > quests):")
        for f in files:
            print(f"  - {f}")

    if args.reset and not args.dry_run:
        ws = Path(args.state_file)
        if ws.exists():
            ws.unlink()
            print(f"\n[reset] {args.state_file} apagado.")

    print(f"\nProcessando {len(files)} arquivo(s) com modelo '{args.model}' "
          f"em {args.passes} passada(s)...")
    if args.dry_run:
        print("[dry-run] Nada sera gravado.")

    state_manager = StateManager(filepath=args.state_file)
    print(f"\n[Ficheiro de estado] {args.state_file}")
    extractor = build_extractor(args.model)

    grand_total = {"contexto_global": 0, "locais": 0, "npcs": 0, "quests": 0}
    for pass_num in range(1, args.passes + 1):
        if args.passes > 1:
            print(f"\n############ PASSADA {pass_num}/{args.passes} ############")
        counts = process_files(files, extractor, state_manager, args, pass_num)
        for k, v in counts.items():
            grand_total[k] += v

    print("\n" + "=" * 50)
    print("Resumo da importacao:")
    print(f"  Itens detectados (somando passadas): {grand_total}")
    if not args.dry_run:
        s = state_manager.state
        print(f"  World state agora tem: {len(s.locais)} locais, "
              f"{len(s.npcs)} NPCs, {len(s.quests)} quests.")
        print(f"  Salvo em: {state_manager.filepath}")


if __name__ == "__main__":
    main()
