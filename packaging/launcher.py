"""Entry point of the built app (feature 014): workers start through ``freeze_support`` first,
so a spawned worker process never starts another LAICA."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from laica.app import main

    sys.exit(main())
