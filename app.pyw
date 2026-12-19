"""Starts Voidrec. Double-click "Start Voidrec.bat" - see voidrec/launcher.py."""
import sys

from voidrec.launcher import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
