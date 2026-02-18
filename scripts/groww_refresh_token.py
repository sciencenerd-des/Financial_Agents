#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys

from growwapi import GrowwAPI


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a Groww access token using the official growwapi SDK")
    parser.add_argument("--api-key", default=os.getenv("GROWW_API_KEY", ""), help="Groww API key")
    parser.add_argument("--secret", default=os.getenv("GROWW_API_SECRET", ""), help="Groww API secret")
    parser.add_argument("--totp", default=os.getenv("GROWW_TOTP", ""), help="Groww TOTP")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if not args.api_key:
        print("Missing --api-key (or GROWW_API_KEY)", file=sys.stderr)
        return 1

    secret = args.secret.strip() or None
    totp = args.totp.strip() or None
    if not secret and not totp:
        print("Provide either --secret (approval API key flow) or --totp (TOTP flow)", file=sys.stderr)
        return 1

    if secret and totp:
        print("Provide only one of --secret or --totp", file=sys.stderr)
        return 1

    try:
        token = GrowwAPI.get_access_token(api_key=args.api_key, secret=secret, totp=totp)
    except Exception as exc:
        print(f"Token generation failed: {exc}", file=sys.stderr)
        return 2

    print("GROWW_ACCESS_TOKEN=" + str(token))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
