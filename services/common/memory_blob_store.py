"""Stocare de fișiere ținută în memorie, folosită doar de teste.

Are aceleași metode ca BlobStore din blob_store.py, dar nu vorbește cu
niciun server: fișierele stau într-un dicționar și dispar la oprirea
programului.
"""


class MemoryBlobStore:
    """Stocarea falsă: ține fișierele în memorie."""

    def __init__(self):
        # Fișierele scrise: calea -> conținutul.
        self.files = {}

    def save(self, path: str, data: bytes) -> None:
        """Scrie un fișier la calea dată. Dă eroare dacă există deja unul acolo."""
        if path in self.files:
            raise FileExistsError(path)
        self.files[path] = data

    def load(self, path: str) -> bytes:
        """Întoarce conținutul fișierului de la calea dată."""
        return self.files[path]

    def delete(self, path: str) -> None:
        """Șterge fișierul de la calea dată."""
        del self.files[path]
