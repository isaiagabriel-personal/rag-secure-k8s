"""Legătura cu modelul de limbaj, prin ruta /v1/chat/completions.

Ruta are același format la Ollama (pe Mac) și la vLLM (în Azure), deci
schimbarea serverului sau a modelului nu atinge codul.

Variabilele de mediu citite:

    LLM_URL    adresa serverului; pe Mac, Ollama de pe macOS
    LLM_MODEL  numele modelului; pe Mac qwen3.5:4b, în Azure Gemma 4 12B
"""

import json
import os
import re
import urllib.request

# După câte secunde fără răspuns cererea e socotită eșuată. Pe Mac, prima
# cerere după o pauză încarcă modelul în memorie.
LLM_TIMEOUT = 120

# „Gândirea” modelului, scrisă de unele modele în text, între <think> și
# </think>. DOTALL: punctul se potrivește și cu trecerea la rând nou.
THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)


def chat(messages: list[dict], tools: list[dict] | None = None) -> dict:
    """Trimite conversația modelului și întoarce mesajul lui.

    Mesajul întors are content (textul, fără „gândire”) și tool_calls (lista
    apelurilor de unealtă, goală dacă modelul a răspuns cu text).
    """
    body = {
        "model": os.environ["LLM_MODEL"],
        "messages": messages,
        # Alege mereu cuvântul cel mai probabil: aceeași întrebare primește
        # același răspuns.
        "temperature": 0,
        # Pornirea fixă a generatorului de numere aleatoare din server: la
        # rulări repetate ale suitei de atacuri, aceeași cerere dă același
        # răspuns și acolo unde temperatura 0 nu ajunge.
        "seed": 42,
    }
    # Fără tools, modelul nu poate cere o căutare, deci trebuie să răspundă.
    if tools:
        body["tools"] = tools
    request = urllib.request.Request(
        os.environ["LLM_URL"] + "/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=LLM_TIMEOUT) as response:
        message = json.load(response)["choices"][0]["message"]
    # Câmpul separat cu „gândirea” (reasoning), pus de unele servere, nu e
    # copiat; din text e scoasă cea scrisă între etichete.
    return {
        "content": THINKING.sub("", message.get("content") or "").strip(),
        "tool_calls": message.get("tool_calls") or [],
    }
