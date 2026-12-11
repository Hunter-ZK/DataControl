"""Check the real local browser login path without logging passwords or cookies."""
import argparse
import getpass
import sys
import httpx


def reason(response):
    try:
        value = response.json()
        detail = value.get("detail") if isinstance(value, dict) else None
    except ValueError:
        detail = None
    known = {"Invalid username or password", "Browser origin or client header rejected",
             "Management access denied", "Organization access denied", "Too many login attempts",
             "Authentication required", "API route not found"}
    return detail if isinstance(detail, str) and detail in known else "See server log"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--surface", choices=("portal", "admin"), default="portal")
    parser.add_argument("--username", required=True)
    args = parser.parse_args()
    origin = "http://127.0.0.1:" + ("5174" if args.surface == "admin" else "5173")
    prefix = "/api/v1/admin/auth" if args.surface == "admin" else "/api/v1/auth"
    password = getpass.getpass("Password (not echoed): ")
    headers = {"Origin": origin, "X-DataControl-Client": "browser"}
    try:
        with httpx.Client(base_url=origin, trust_env=False, timeout=20) as client:
            login = client.post(prefix + "/login", json={"username": args.username.strip(),
                                "password": password, "transport": "cookie"}, headers=headers)
            print("Login through frontend:", login.status_code)
            if login.status_code != 200:
                print(reason(login))
                return 1
            check = client.get(prefix + "/me")
            print("Session check:", check.status_code)
            if check.status_code != 200:
                print(reason(check))
                return 1
            user = check.json().get("data", {})
            if user.get("username") != args.username.strip():
                print("Unexpected identity")
                return 1
            print("LOGIN OK; role:", user.get("role"), "scopedPilot:", user.get("scopedPilot"))
            logout = client.post(prefix + "/logout", headers=headers)
            print("Diagnostic session logout:", logout.status_code)
            return 0 if logout.status_code == 200 else 1
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        print("Login diagnostic failed:", type(exc).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
