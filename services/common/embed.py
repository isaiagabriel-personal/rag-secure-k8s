"""Legătura cu serviciul embed, care calculează vectorii textelor cu bge-m3.

O folosesc worker, pentru fragmente, și api, pentru întrebări.

Variabila de mediu citită:

    EMBED_URL  adresa serviciului; în cluster, http://embed
"""

import json
import os
import urllib.request

# Câte texte pleacă într-o cerere. Serviciul e folosit și pentru întrebările
# utilizatorilor: o întrebare venită între două loturi așteaptă cel mult un
# lot, aproximativ o secundă pe CPU.
BATCH = 2
# După câte secunde fără răspuns cererea e socotită eșuată. Cererile venite
# deodată sunt calculate de embed într-un lot comun, care pe CPU poate dura
# peste un minut.
EMBED_TIMEOUT = 120
# Cât așteaptă verificarea din embed_ready; /info răspunde în milisecunde.
READY_TIMEOUT = 5


def embed_ready() -> None:
    """Aruncă o eroare dacă serviciul embed nu răspunde.

    /info răspunde fără să treacă prin model, deci nu așteaptă după loturile
    în calcul.
    """
    urllib.request.urlopen(
        os.environ["EMBED_URL"] + "/info", timeout=READY_TIMEOUT
    ).close()


def embed(texts: list[str], beat=lambda: None) -> list[list[float]]:
    """Întoarce vectorul fiecărui text, în aceeași ordine.

    beat e chemat după fiecare lot, ca un document lung să nu pară o buclă
    blocată.
    """
    vectors = []
    # 0, BATCH, 2 * BATCH...: începutul fiecărui lot.
    for start in range(0, len(texts), BATCH):
        body = json.dumps({"inputs": texts[start : start + BATCH]}).encode()
        # O cerere cu corp e trimisă ca POST.
        request = urllib.request.Request(
            os.environ["EMBED_URL"] + "/embed",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        # Răspunsul e o listă JSON cu câte un vector pentru fiecare text.
        with urllib.request.urlopen(request, timeout=EMBED_TIMEOUT) as response:
            vectors.extend(json.load(response))
        beat()
    return vectors
