"""GitHub Releases üzerinden güncelleme kontrolü."""
import requests

# Yer tutucu: ileride kendi repo adresinizle değiştirin.
GITHUB_REPO = "emr9402/AndroidYansit"
CURRENT_VERSION = "1.0.0"


def _parse(v: str):
    v = v.strip().lstrip("vV")
    parts = []
    for p in v.split("."):
        digits = "".join(c for c in p if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def check_for_update(repo: str = GITHUB_REPO, current: str = CURRENT_VERSION):
    """Yeni sürüm varsa {'version','url','notes'} döner, yoksa None."""
    try:
        r = requests.get(
            f"https://api.github.com/repos/{repo}/releases/latest",
            headers={"Accept": "application/vnd.github+json"},
            timeout=8,
        )
        if r.status_code != 200:
            return None
        data = r.json()
        tag = data.get("tag_name", "")
        if tag and _parse(tag) > _parse(current):
            return {
                "version": tag,
                "url": data.get("html_url", f"https://github.com/{repo}/releases"),
                "notes": data.get("body", ""),
            }
    except Exception:
        pass
    return None
