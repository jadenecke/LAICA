"""``python -m laica [folder]``"""

import multiprocessing
import sys

from laica.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # the optional RAW worker process in frozen builds
    sys.exit(main())
