"""Stocarea de fișiere: aici stau documentele încărcate."""

from typing import BinaryIO

from azure.storage.blob import BlobServiceClient

# Mărimea, în octeți, a unei bucăți trimise către stocare.
BLOCK_BYTES = 4 * 1024 * 1024


class BlobStore:
    """Stocarea reală: scrie și citește fișiere din Azurite sau Azure Blob Storage."""

    def __init__(self, connection_string: str, container_name: str):
        # Clientul contului de stocare. Adresa, numele contului și cheia sunt
        # toate în connection_string.
        # max_single_put_size: până la această mărime, biblioteca citește
        # fișierul întreg în memorie și îl trimite într-o singură cerere; peste
        # ea, îl trimite în bucăți de câte BLOCK_BYTES. Valoarea ei implicită
        # e 64 MB, mai mult decât are voie să ocupe un pod.
        account = BlobServiceClient.from_connection_string(
            connection_string, max_single_put_size=BLOCK_BYTES
        )
        # Containerul: grupul în care stau toate fișierele aplicației.
        self.container = account.get_container_client(container_name)
        # Creează containerul dacă nu există deja.
        if not self.container.exists():
            self.container.create_container()

    def save(self, path: str, file: BinaryIO) -> None:
        """Scrie la calea dată conținutul unui fișier deschis.

        Fișierul e citit bucată cu bucată, de la poziția la care se află, deci
        nu ajunge întreg în memorie. Dă eroare dacă la cale există deja un
        fișier.
        """
        self.container.upload_blob(name=path, data=file)

    def load(self, path: str) -> bytes:
        """Întoarce conținutul fișierului de la calea dată."""
        return self.container.download_blob(path).readall()

    def delete(self, path: str) -> None:
        """Șterge fișierul de la calea dată."""
        self.container.delete_blob(path)
