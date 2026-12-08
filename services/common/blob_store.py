"""Stocarea de fișiere: aici stau documentele încărcate."""

from typing import BinaryIO

from azure.storage.blob import BlobServiceClient

# Mărimea, în octeți, a unei bucăți trimise către stocare sau primite de la ea.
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
        # max_single_get_size: cât aduce prima cerere a unei descărcări.
        # Valoarea ei implicită e 32 MB; cu BLOCK_BYTES, și prima bucată e la
        # fel de mică precum cele care urmează.
        account = BlobServiceClient.from_connection_string(
            connection_string,
            max_single_put_size=BLOCK_BYTES,
            max_single_get_size=BLOCK_BYTES,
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

    def load(self, path: str, file: BinaryIO) -> None:
        """Scrie conținutul de la calea dată într-un fișier deschis pentru scriere.

        Conținutul e adus bucată cu bucată și fiecare bucată e scrisă imediat,
        deci nu ajunge întreg în memorie.
        """
        # download_blob deschide descărcarea; readinto aduce bucățile și le
        # scrie pe rând în fișierul primit.
        self.container.download_blob(path).readinto(file)

    def delete(self, path: str) -> None:
        """Șterge fișierul de la calea dată."""
        self.container.delete_blob(path)
