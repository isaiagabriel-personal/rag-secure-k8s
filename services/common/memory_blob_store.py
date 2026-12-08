"""Stocare de fișiere ținută în memorie, folosită doar de teste.

Are aceleași metode ca BlobStore din blob_store.py, dar nu vorbește cu
niciun server: fișierele stau într-un dicționar și dispar la oprirea
programului.
"""

from typing import BinaryIO


class MemoryBlobStore:
    """Stocarea falsă: ține fișierele în memorie."""

    def __init__(self):
        # Fișierele scrise: calea -> conținutul.
        self.files = {}

    def save(self, path: str, file: BinaryIO) -> None:
        """Scrie la calea dată conținutul unui fișier deschis.

        Dă eroare dacă la cale există deja un fișier.
        """
        if path in self.files:
            raise FileExistsError(path)
        self.files[path] = file.read()

    def load(self, path: str, file: BinaryIO) -> None:
        """Scrie conținutul de la calea dată într-un fișier deschis pentru scriere."""
        file.write(self.files[path])

    def delete(self, path: str) -> None:
        """Șterge fișierul de la calea dată."""
        del self.files[path]
