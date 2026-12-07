"""wsb package.

2026-12-08 (new PC DESKTOP-FV0KV88): a freshly installed Windows ships only ~40 trusted root certificates and downloads the
rest the first time Windows itself needs one. Python's OpenSSL never triggers that download, so TWSE, TPEx, MOF Japan and
others failed with CERTIFICATE_VERIFY_FAILED ("self signed certificate in certificate chain" / "unable to get local issuer
certificate") until a browser happened to visit them. truststore makes every ssl context verify through the operating
system's own store (which fetches missing roots and intermediates), so certificate checks stay on and work on any new PC.
It runs here, before aiohttp/requests are imported, so their default contexts pick it up.
"""
try:
    import truststore as _truststore

    _truststore.inject_into_ssl()
except Exception:  # noqa: BLE001  (not installed / unsupported platform → keep Python's default verification)
    pass
