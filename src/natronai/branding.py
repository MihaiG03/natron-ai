"""Central identity for Natron AI V2.

Every user-visible name, version string and installer/PE metadata field is
defined here so a rebrand touches exactly one file.
"""

APP_NAME = "Natron AI V2"
APP_ID = "NatronAIV2"
APP_EXE = "NatronAIV2.exe"

VERSION = "2.0.0"
VERSION_PE = "2.0.0.0"

COMPANY = "Natron AI contributors"
DESCRIPTION = "Natron AI V2 - Autonomous Motion Graphics Engine"
COPYRIGHT = "Copyright (C) 2026"

# Publisher URL used by the installer; kept blank rather than invented.
PUBLISHER_URL = ""


def banner():
    return "%s %s - %s" % (APP_NAME, VERSION, DESCRIPTION)
