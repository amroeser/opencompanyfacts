import sys

from app.db import connect

if "--phrases" in sys.argv:                 # the earlier phrase method (kept for comparison)
    from app.trends import main
    main(sys.argv[1:])
else:
    from app.trends.topics import build
    with connect() as conn:
        build(conn)
