"""Academic Studio CLI (`astudio`) — P0 surface over the shared headless core."""

__all__ = ["main"]


def main() -> None:
    from studio.cli.main import app

    app()
