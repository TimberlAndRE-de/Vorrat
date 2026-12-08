"""Local-only first administrator setup: python -m app.auth_admin."""
import getpass
import argparse

from app import auth


def main():
    parser = argparse.ArgumentParser(description="Local identity administration")
    parser.add_argument("command", choices=["bootstrap", "revoke-sessions"], nargs="?", default="bootstrap")
    args = parser.parse_args()
    if args.command == "revoke-sessions":
        auth.initialize()
        with auth.AuthSession() as db:
            db.execute(auth.delete(auth.Session))
            db.commit()
        print("All sessions revoked. Users must sign in again.")
        return
    name = input("Initial administrator username: ")
    password = getpass.getpass("Password (15–128 characters): ")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match")
    auth.bootstrap(name, password)
    print("Initial administrator created. Sign in through the application.")


if __name__ == "__main__":
    main()
