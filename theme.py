import atexit
import os
import re
import select as _select
import shutil
import sys
import termios
import threading
import time
import tty

enabled = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
animated = enabled and not os.environ.get("MOVIE_NOANIM")
