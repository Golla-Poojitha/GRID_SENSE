"""Print a short-lived operator token for manual testing (Swagger /docs, curl). Never commit tokens.
Usage (from services/agent):  python scripts/make_dev_token.py [sub] [role]
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jwt  # noqa: E402

from app.core import config  # noqa: E402

if not config.JWT_SECRET:
    sys.exit("JWT_SECRET is not set in gridsense/.env")
sub = sys.argv[1] if len(sys.argv) > 1 else "operator1"
role = sys.argv[2] if len(sys.argv) > 2 else "operator"
print(jwt.encode({"sub": sub, "role": role, "exp": int(time.time()) + 8 * 3600}, config.JWT_SECRET, algorithm="HS256"))
