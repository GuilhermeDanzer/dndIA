"""
test_compare_models.py
======================

Compara velocidade E qualidade entre modelos do Ollama em prompts
realistas para o caso de uso de D&D Master Assistant.

USO:
    python test_compare_models.py
    python test_compare_models.py --models qwen2.5:7b qwen2.5:14b
    python test_compare_models.py --models qwen2.5:3b qwen2.5:7b qwen2.5:14b
    python test_compare_models.py --output comparacao.md

O QUE FAZ:
- Roda 5 prompts fixos em CADA modelo
- Mede TTFT e eval rate (tok/s) por prompt
- Salva todas as respostas num arquivo .md lado-a-lado
- Imprime tabela final com a media de velocidade por modelo

Apos rodar, abra o arquivo `comparacao.md` num editor com preview
markdown e compare visualmente as respostas.

PROMPTS USADOS:
1. Criar um NPC vilão (criatividade, nomes)
2. Descrever uma cidade portuaria perigosa (prosa descritiva)
3. Desenhar um arco de quest com 3 atos (coerencia narrativa)
4. Extrair JSON estruturado (saida estruturada / scribe)
5. Balancear um encontro de combate (raciocinio mecanico)
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"

DEFAULT_MODELS = ["qwen2.5:7b", "qwen2.5:14b"]

# Prompts realistas para o caso de uso. Curtos o bastante para comparar
# rapido, complexos o bastante para diferenciar modelos.
PROMPTS = [
    {
        "id": "npc",
        "title": "1. Criar NPC vilao",
        "what_to_evaluate": "Criatividade do nome, originalidade do conceito, consistencia do tom medieval-fantasia, evita cliches em ingles.",
        "prompt": (
            "Crie um vilao para uma campanha de D&D 5e ambientada em um reino "
            "medieval com toques de Wuxia. Forneca: nome (em portugues ou nome "
            "proprio inventado), aparencia em 2 frases, motivacao em 2 frases, "
            "e um plot twist sobre ele. Responda em portugues brasileiro. "
            "Maximo 250 palavras."
        ),
        "num_predict": 400,
    },
    {
        "id": "lugar",
        "title": "2. Descrever cidade portuaria perigosa",
        "what_to_evaluate": "Riqueza de detalhes sensoriais, atmosfera, evita generalidades.",
        "prompt": (
            "Descreva uma cidade portuaria perigosa para uma sessao de D&D, "
            "como se fosse o Mestre narrando para os jogadores ao chegarem la "
            "pela primeira vez. Inclua sons, cheiros, tipos de pessoas, "
            "perigos imediatos. Responda em portugues brasileiro. "
            "Maximo 200 palavras."
        ),
        "num_predict": 400,
    },
    {
        "id": "quest",
        "title": "3. Arco de quest em 3 atos",
        "what_to_evaluate": "Coerencia entre os atos, escalada de tensao, ganchos para os jogadores.",
        "prompt": (
            "Desenhe um arco de quest em 3 atos para personagens de nivel 3-5 "
            "em D&D 5e. Tema: investigacao de desaparecimentos numa vila de "
            "pescadores. Cada ato deve ter: titulo, situacao inicial, conflito "
            "central, e gancho para o proximo ato. Responda em portugues "
            "brasileiro."
        ),
        "num_predict": 600,
    },
    {
        "id": "json",
        "title": "4. Saida JSON estruturada (Escrivao)",
        "what_to_evaluate": "Validade do JSON, fidelidade ao schema, ausencia de texto extra.",
        "prompt": (
            "Voce e um Escrivao de campanha. Extraia o seguinte texto para um "
            "JSON com a estrutura exata abaixo. Devolva APENAS JSON valido, "
            "sem markdown, sem texto antes ou depois.\n\n"
            "TEXTO: 'Mateus, um anao paladino com tatuagens runicas, vive em "
            "Forja de Acos (uma cidade industrial cercada de vulcoes). Ele e "
            "aliado dos jogadores e ajuda na quest \"Corrupcao no Conselho\" "
            "que tambem envolve a Sacerdotisa Ilara.'\n\n"
            "SCHEMA:\n"
            "{\"locais\": {\"NomeLocal\": {\"descricao\": \"...\", \"tipo\": \"...\"}},"
            " \"npcs\": {\"NomeNPC\": {\"status\": \"...\", \"descricao\": \"...\","
            " \"relacao\": \"...\", \"localizacao\": \"...\"}},"
            " \"quests\": [{\"nome\": \"...\", \"status\": \"...\", \"descricao\": \"...\","
            " \"npcs_envolvidos\": [\"...\"], \"locais_envolvidos\": [\"...\"]}]}"
        ),
        "num_predict": 500,
        "format_json": True,
    },
    {
        "id": "balance",
        "title": "5. Balancear encontro de combate",
        "what_to_evaluate": "Aplicacao correta de CR e XP budget, justificativa do balanceamento.",
        "prompt": (
            "Em D&D 5e, balanceie um encontro DESAFIADOR (nao mortal) para "
            "um grupo de 4 personagens nivel 4. Tema: emboscada de bandidos "
            "lideres de um culto. Liste os monstros (com CR de cada), o XP "
            "total, calcule o XP threshold do grupo para 'difficult', e "
            "explique por que esse encontro fica desafiador mas nao mata o "
            "grupo. Responda em portugues brasileiro."
        ),
        "num_predict": 500,
    },
]


def run_prompt(model: str, prompt: str, num_predict: int = 400,
               format_json: bool = False, timeout: int = 180) -> dict:
    """Roda um prompt e retorna {response, ttft, eval_rate, eval_count, total_s, ...}."""
    body_dict = {
        "model": model,
        "prompt": prompt,
        "stream": True,
        "options": {
            "num_predict": num_predict,
            "temperature": 0.7,
        },
    }
    if format_json:
        body_dict["format"] = "json"

    body = json.dumps(body_dict).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL, data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()
    first_token_time = None
    response_chunks = []
    final_stats = None

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            if not raw.strip():
                continue
            chunk = json.loads(raw)
            text = chunk.get("response", "")
            if text:
                if first_token_time is None:
                    first_token_time = time.perf_counter()
                response_chunks.append(text)
            if chunk.get("done"):
                final_stats = chunk
                break

    end = time.perf_counter()
    response = "".join(response_chunks)
    total_s = end - start
    ttft_s = (first_token_time - start) if first_token_time else total_s

    eval_count = (final_stats or {}).get("eval_count", 0)
    eval_duration_s = (final_stats or {}).get("eval_duration", 0) / 1e9
    load_duration_s = (final_stats or {}).get("load_duration", 0) / 1e9
    eval_rate = (eval_count / eval_duration_s) if eval_duration_s > 0 else 0

    return {
        "response": response,
        "ttft_s": ttft_s,
        "total_s": total_s,
        "load_s": load_duration_s,
        "eval_count": eval_count,
        "eval_rate": eval_rate,
    }


def warmup_model(model: str):
    """Faz uma chamada minima para o modelo entrar em VRAM."""
    print(f"  [warmup] {model}...", end=" ", flush=True)
    try:
        run_prompt(model, "oi", num_predict=5, timeout=120)
        print("ok")
    except Exception as e:
        print(f"FALHOU: {e}")
        raise


def model_exists(model: str) -> bool:
    """Checa se o modelo esta puxado no Ollama."""
    try:
        body = json.dumps({"name": model}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/show",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=5)
        return True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise
    except Exception:
        return False


def write_markdown(results: dict, prompts: list, models: list, output_path: str):
    """Salva todas as respostas + metricas em um markdown comparativo."""
    lines = []
    lines.append(f"# Comparacao de Modelos Ollama")
    lines.append("")
    lines.append(f"Gerado em: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")
    lines.append(f"**Modelos comparados:** {', '.join(f'`{m}`' for m in models)}")
    lines.append("")

    # ----- Sumario de velocidade -----
    lines.append("## Resumo de velocidade")
    lines.append("")
    lines.append("| Modelo | Eval rate medio | TTFT medio | Total medio |")
    lines.append("|---|---:|---:|---:|")
    for m in models:
        rates = [r["eval_rate"] for r in results[m].values() if r and r["eval_rate"]]
        ttfts = [r["ttft_s"] for r in results[m].values() if r]
        totals = [r["total_s"] for r in results[m].values() if r]
        if rates:
            avg_rate = sum(rates) / len(rates)
            avg_ttft = sum(ttfts) / len(ttfts)
            avg_total = sum(totals) / len(totals)
            lines.append(f"| `{m}` | {avg_rate:.1f} tok/s | {avg_ttft:.2f}s | {avg_total:.2f}s |")
        else:
            lines.append(f"| `{m}` | (sem dados) | - | - |")
    lines.append("")

    # ----- Por prompt, lado a lado -----
    lines.append("## Respostas por prompt")
    lines.append("")
    lines.append("Compare cada secao visualmente. O que tem **escolha de palavras**, "
                 "**originalidade**, **adesao ao prompt** e **estrutura** melhor?")
    lines.append("")

    for p in prompts:
        lines.append(f"### {p['title']}")
        lines.append("")
        lines.append(f"**O que avaliar:** {p['what_to_evaluate']}")
        lines.append("")
        lines.append(f"<details><summary>Ver prompt enviado</summary>")
        lines.append("")
        lines.append("```")
        lines.append(p["prompt"])
        lines.append("```")
        lines.append("")
        lines.append("</details>")
        lines.append("")

        for m in models:
            r = results[m].get(p["id"])
            lines.append(f"#### `{m}`")
            if not r:
                lines.append("")
                lines.append("_(falhou ou nao executado)_")
                lines.append("")
                continue

            lines.append("")
            lines.append(f"`{r['eval_count']} tok` em `{r['total_s']:.2f}s` "
                         f"(`{r['eval_rate']:.1f} tok/s`, TTFT `{r['ttft_s']:.2f}s`)")
            lines.append("")
            lines.append("```")
            lines.append(r["response"].strip())
            lines.append("```")
            lines.append("")

        lines.append("---")
        lines.append("")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def parse_args():
    parser = argparse.ArgumentParser(
        description="Compara velocidade e qualidade entre modelos do Ollama.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS,
                        help=f"Modelos a comparar (default: {' '.join(DEFAULT_MODELS)})")
    parser.add_argument("--output", default="comparacao.md",
                        help="Arquivo de saida (default: comparacao.md)")
    parser.add_argument("--skip-warmup", action="store_true",
                        help="Nao faz chamada de warmup antes (1a passada conta no tempo)")
    return parser.parse_args()


def main():
    args = parse_args()

    print("=" * 64)
    print(" COMPARACAO DE MODELOS OLLAMA")
    print("=" * 64)
    print(f"Modelos: {', '.join(args.models)}")
    print(f"Prompts: {len(PROMPTS)}")
    print(f"Saida:   {args.output}")
    print("=" * 64)
    print()

    # ----- Validar modelos disponiveis -----
    missing = []
    for m in args.models:
        if not model_exists(m):
            missing.append(m)
    if missing:
        print(f"ERRO: os seguintes modelos nao estao puxados:")
        for m in missing:
            print(f"  - {m}")
            print(f"    Faca:  ollama pull {m}")
        sys.exit(1)

    # ----- Warmup -----
    if not args.skip_warmup:
        print("Aquecendo modelos (carregando em VRAM)...")
        for m in args.models:
            try:
                warmup_model(m)
            except Exception:
                print(f"  Erro no warmup de {m}, abortando.")
                sys.exit(2)
        print()

    # ----- Roda os prompts -----
    results = {m: {} for m in args.models}
    total_prompts = len(PROMPTS) * len(args.models)
    done = 0

    for p in PROMPTS:
        print(f"\n>>> Prompt {p['id']}: {p['title']}")
        for m in args.models:
            done += 1
            print(f"   [{done:2d}/{total_prompts}] {m:25s}", end=" ", flush=True)
            try:
                r = run_prompt(
                    m, p["prompt"],
                    num_predict=p.get("num_predict", 400),
                    format_json=p.get("format_json", False),
                )
                results[m][p["id"]] = r
                print(f"-> {r['eval_count']:4d} tok em "
                      f"{r['total_s']:.1f}s "
                      f"({r['eval_rate']:.1f} tok/s)")
            except Exception as e:
                results[m][p["id"]] = None
                print(f"FALHOU: {e}")

    # ----- Tabela final -----
    print()
    print("=" * 64)
    print(" RESULTADO")
    print("=" * 64)
    print(f"{'Modelo':<25} {'Eval medio':>12} {'TTFT medio':>12} {'Total medio':>12}")
    print("-" * 64)
    for m in args.models:
        rates = [r["eval_rate"] for r in results[m].values() if r and r["eval_rate"]]
        ttfts = [r["ttft_s"] for r in results[m].values() if r]
        totals = [r["total_s"] for r in results[m].values() if r]
        if rates:
            print(f"{m:<25} "
                  f"{sum(rates)/len(rates):>9.1f} t/s "
                  f"{sum(ttfts)/len(ttfts):>9.2f}s  "
                  f"{sum(totals)/len(totals):>9.2f}s")
        else:
            print(f"{m:<25} (sem dados)")
    print()

    # ----- Salva markdown -----
    write_markdown(results, PROMPTS, args.models, args.output)
    print(f"Respostas completas salvas em: {args.output}")
    print(f"Abra esse arquivo num editor com preview de markdown para")
    print(f"comparar a qualidade visualmente.")


if __name__ == "__main__":
    main()
