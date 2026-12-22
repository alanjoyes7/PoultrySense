"""Backwards-compatible command for the single training package."""

if __package__:
    from .prepare_t4 import build
else:
    from prepare_t4 import build

if __name__ == "__main__":
    build()
