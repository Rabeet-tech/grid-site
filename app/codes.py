"""Random codes people have to read, type or say out loud."""

import secrets

ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no 0/O, 1/I/L or U


def _block() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(4))


def reference() -> str:
    """For applications. Useless without the matching email."""
    return f"GRID-{_block()}-{_block()}"


def ticket() -> str:
    """For tickets. 59 random bits, because holding the code is what proves the ticket is yours."""
    return f"{_block()}-{_block()}-{_block()}"
