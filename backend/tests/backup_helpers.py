"""The owner's restore as the app does it: preview first, then the PIN and a deliberate confirmation."""

PIN = "4071"


def _owner_pin(client, pin):
    if not client.get("/api/auth/role").json()["pin_is_set"]:
        assert client.post("/api/auth/pin", json={"pin": pin}).status_code == 200


def restore_as_owner(client, filename, pin=PIN):
    _owner_pin(client, pin)
    preview = client.get("/api/backups/preview", params={"filename": filename})
    if preview.status_code != 200:
        return preview
    return client.post("/api/restore", json={
        "filename": filename, "set_id": preview.json()["set_id"], "pin": pin, "confirmed": True,
    })


def try_restore(client, filename, pin=PIN):
    """Skip the preview, so the restore itself has to refuse a bad set."""
    _owner_pin(client, pin)
    return client.post("/api/restore", json={"filename": filename, "set_id": "0" * 32, "pin": pin, "confirmed": True})
