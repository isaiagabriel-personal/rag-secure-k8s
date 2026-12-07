"""Legătura cu stocarea de fișiere, în care stau documentele încărcate.

Local stocarea e Azurite, în Azure e Azure Blob Storage; codul e același,
diferă doar variabilele de mediu citite:

    BLOB_CONNECTION_STRING  adresa stocării, numele contului și cheia lui
    BLOB_CONTAINER          containerul în care stau fișierele aplicației
"""

import os

from common.blob_store import BlobStore

# Obiectul prin care api scrie și șterge fișiere. Gol până la prima folosire.
blob_store = None


def get_blob_store() -> BlobStore:
    """Întoarce legătura cu stocarea, creată la prima folosire.

    Fiind creată abia atunci, serviciul pornește și când stocarea nu
    răspunde. Dacă lipsește o variabilă, os.environ[...] dă o eroare care îi
    spune numele.
    """
    global blob_store
    if blob_store is None:
        blob_store = BlobStore(
            os.environ["BLOB_CONNECTION_STRING"], os.environ["BLOB_CONTAINER"]
        )
    return blob_store
