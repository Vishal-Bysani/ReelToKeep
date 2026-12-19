#!/usr/bin/env python3
"""
One-time helper to get a Google Keep master token (needed by gkeepapi).

1. Open https://accounts.google.com/EmbeddedSetup in your browser and log in
   with the Google account that owns your Keep notes. Click "I agree".
   (The page may load forever afterwards - that's expected.)
2. In the browser dev tools (Application/Storage -> Cookies), copy the value of
   the cookie named "oauth_token" (it starts with "oauth2_4/").
3. Run:  python get_master_token.py you@gmail.com
   and paste the cookie value when asked.

The printed master token gives FULL access to your Google account.
Store it like a password (e.g. in a .env file that is never shared or committed).
"""
import sys
import gpsoauth

email = sys.argv[1] if len(sys.argv) > 1 else input("Google email: ")
oauth_token = input("oauth_token cookie value: ").strip()

# any 16-hex-digit string works as a fake Android device id
result = gpsoauth.exchange_token(email, oauth_token, "0123456789abcdef")
if "Token" in result:
    print("\nMaster token:\n" + result["Token"])
else:
    print("Failed:", result)
