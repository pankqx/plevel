"""Where the packaged app starts: the same as `python -m plevel`."""
import sys

if sys.argv[1:2] == ["--check"]:        # Test Drive runs a small file: no window, nothing else loaded
    from plevel.system import check_file
    check_file(*sys.argv[2:4])
else:
    from plevel.__main__ import main
    raise SystemExit(main())
