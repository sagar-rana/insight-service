"""Print a JWT for a tenant:  python make_token.py flipkart"""

import sys

from insights.auth import issue_token
from insights.config import Settings

if __name__ == "__main__":
    secret = Settings().jwt_secret
    if not secret:
        sys.exit("JWT_SECRET is not set")
    tenant = sys.argv[1] if len(sys.argv) > 1 else "flipkart"
    print(issue_token(tenant, secret, ttl_minutes=24 * 60))
