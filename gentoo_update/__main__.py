"""Entry point: run with `python -m gentoo_update`."""

from gentoo_update.app import GentooUpdateApp


def main() -> None:
    app = GentooUpdateApp()
    app.run()


if __name__ == "__main__":
    main()