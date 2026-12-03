import argparse
import getpass

from .auth import hash_password
from .config import Settings
from .db import Database


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["migrate", "hash-password"])
    command = parser.parse_args().command
    if command == "migrate":
        Database(Settings.from_env().database_url).migrate()
        print("Migraciones verificadas.")
        return
    password = getpass.getpass("Contraseña administrativa (mínimo 14 caracteres): ")
    if len(password) < 14 or len(password) > 1024:
        parser.exit(2, "Usa entre 14 y 1024 caracteres.\n")
    if password != getpass.getpass("Confirma la contraseña: "):
        parser.exit(2, "Las contraseñas no coinciden.\n")
    print(hash_password(password))


if __name__ == "__main__":
    main()
