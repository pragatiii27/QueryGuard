"""Create .env with random secrets, or add settings that a newer version needs.

Values that are already set are never changed.
"""

import base64
import os
import secrets

from app.core.config import ENV_FILE, REPO_ROOT


def _new_secret(name: str) -> str | None:
    if name.endswith("PASSWORD"):
        return secrets.token_urlsafe(24)
    if name == "JWT_SECRET":
        return secrets.token_urlsafe(48)
    if name == "CREDENTIAL_KEYS":
        return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    return None


def _settings(text: str) -> dict[str, str]:
    pairs = (line.split("=", 1) for line in text.splitlines() if "=" in line and line[0] != "#")
    return {name.strip(): value.strip() for name, value in pairs}


def complete(template: str, existing: str) -> tuple[str, list[str]]:
    """Return the new file text and the names that were filled in."""
    current = _settings(existing)
    added: dict[str, str] = {}
    for name, default in _settings(template).items():
        value = default or _new_secret(name) or ""
        # Optional settings are added empty, so there is a line to fill in.
        if name not in current or (value and not current[name]):
            added[name] = value

    lines = [
        line
        for line in existing.splitlines()
        # Drop an empty "NAME=" line when we are about to write its value.
        if line.split("=", 1)[0].strip() not in added
    ]
    lines += [f"{name}={value}" for name, value in added.items()]
    return "\n".join(lines) + "\n", list(added)


def main() -> None:
    template = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    existing = (
        ENV_FILE.read_text(encoding="utf-8-sig")
        if ENV_FILE.exists()
        else "# Local secrets. Never commit this file. .env.example explains each setting.\n"
    )
    text, added = complete(template, existing)
    if not added:
        print(".env is complete.")
        return
    # Write to the side first, so a crash cannot leave half a file.
    temporary = ENV_FILE.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, ENV_FILE)
    print(f"Added to .env: {', '.join(added)}")


if __name__ == "__main__":
    main()
