import argparse
import json
import sys
import time
import urllib.error
import urllib.request

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_MODEL = "qwen2.5:14b"
DEFAULT_PROMPT = "Explique em 3 frases o papel de um mestre de D&D."


def benchmark(model: str, prompt: str, num_predict: int) -> dict:
    body = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": True,
            "options": {"num_predict": num_predict, "temperature": 0.2},
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        OLLAMA_URL,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()
    first_token_time = None
    final_stats = {}

    with urllib.request.urlopen(req) as resp:
        for raw in resp:
            if not raw.strip():
                continue
            chunk = json.loads(raw.decode("utf-8"))
            if chunk.get("response") and first_token_time is None:
                first_token_time = time.perf_counter()
            if chunk.get("done"):
                final_stats = chunk
                break

    end = time.perf_counter()

    ttft_s = (first_token_time - start) if first_token_time else (end - start)
    eval_count = int(final_stats.get("eval_count", 0))
    eval_duration_s = float(final_stats.get("eval_duration", 0)) / 1e9
    tok_s = (eval_count / eval_duration_s) if eval_duration_s > 0 else 0.0

    return {
        "ttft_s": ttft_s,
        "tok_s": tok_s,
        "eval_count": eval_count,
        "eval_duration_s": eval_duration_s,
        "total_s": end - start,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Teste rapido de TTFT e tok/s do Ollama.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Modelo no Ollama.")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="Prompt de teste.")
    parser.add_argument("--num-predict", type=int, default=256, help="Maximo de tokens de saida.")
    args = parser.parse_args()

    print(f"Modelo: {args.model}")
    print(f"Endpoint: {OLLAMA_URL}")
    print("Executando benchmark...\n")

    try:
        result = benchmark(args.model, args.prompt, args.num_predict)
    except urllib.error.URLError as exc:
        print(f"Erro ao conectar no Ollama: {exc}")
        print("Confirme se o servico esta no ar em http://127.0.0.1:11434")
        return 2
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        print(f"Erro HTTP {exc.code}: {detail}")
        return 2

    print(f"TTFT: {result['ttft_s']:.2f}s")
    print(
        f"Geracao: {result['eval_count']} tokens em "
        f"{result['eval_duration_s']:.2f}s -> {result['tok_s']:.1f} tok/s"
    )
    print(f"Tempo total: {result['total_s']:.2f}s")
    print()

    if result["tok_s"] >= 25:
        print("OK: passou de 25 tok/s (GPU provavelmente ativa com ROCm).")
    else:
        print("ALERTA: abaixo de 25 tok/s (pode estar em CPU ou ROCm mal configurado).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
