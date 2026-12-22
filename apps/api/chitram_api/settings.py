"""Runtime settings. Tenant is the seam for later multi-tenant hosting."""
import os

TENANT = os.environ.get("CHITRAM_TENANT", "local")
WEB_DIST = os.environ.get("CHITRAM_WEB_DIST", "")
