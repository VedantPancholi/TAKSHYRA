"""Create local development credentials once; never replace an existing .env."""

import secrets
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    template = (root / ".env.example").read_text(encoding="utf-8")
    lines = [line.split("=", 1)[0] + "=" + secrets.token_hex(24)
             if "=REPLACE_WITH_A_RANDOM_LOCAL_PASSWORD" in line else line
             for line in template.splitlines()]
    try:
        with (root / ".env").open("x", encoding="utf-8") as target:
            target.write("\n".join(lines) + "\n")
    except FileExistsError:
        existing = dict(line.split("=", 1) for line in (root / ".env").read_text(encoding="utf-8").splitlines()
                        if "=" in line and not line.lstrip().startswith("#"))
        required = [line.split("=", 1)[0] for line in template.splitlines()
                    if "=REPLACE_WITH_A_RANDOM_LOCAL_PASSWORD" in line]
        missing = [key for key in required if len(existing.get(key, "").strip()) < 16
                   or existing.get(key, "").startswith("REPLACE_WITH")]
        if missing:
            print("Kept existing .env. Set unique random values (16+ characters) for: " + ", ".join(missing))
            return 1
        print(".env already exists; kept your existing configuration.")
        return 0
    print("Created .env with unique local credentials. Keep this file private.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
