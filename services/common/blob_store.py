"""Stocarea de fișiere: aici stau documentele încărcate."""

from azure.storage.blob import BlobServiceClient


class BlobStore:
    """Stocarea reală: scrie și citește fișiere din Azurite sau Azure Blob Storage."""

    def __init__(self, connection_string: str, container_name: str):
        # Clientul contului de stocare. Adresa, numele contului și cheia sunt
        # toate în connection_string.
        account = BlobServiceClient.from_connection_string(connection_string)
        # Containerul: grupul în care stau toate fișierele aplicației.
        self.container = account.get_container_client(container_name)
        # Creează containerul dacă nu există deja.
        if not self.container.exists():
            self.container.create_container()

    def save(self, path: str, data: bytes) -> None:
        """Scrie un fișier la calea dată. Dă eroare dacă există deja unul acolo."""
        self.container.upload_blob(name=path, data=data)

    def load(self, path: str) -> bytes:
        """Întoarce conținutul fișierului de la calea dată."""
        return self.container.download_blob(path).readall()

    def delete(self, path: str) -> None:
        """Șterge fișierul de la calea dată."""
        self.container.delete_blob(path)
