import os, sys
from datetime import datetime, timedelta, timezone
import jwt

secret = os.getenv("JWT_SECRET")
if not secret:
    sys.exit("Set JWT_SECRET before generating a development token")
print(jwt.encode({"sub":"local-operator","role":"operator","exp":datetime.now(timezone.utc)+timedelta(hours=8)}, secret, algorithm="HS256"))
