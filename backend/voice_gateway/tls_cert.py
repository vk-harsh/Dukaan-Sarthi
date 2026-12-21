"""
Phase 15 G1/G2: Ephemeral self-signed TLS certificate generator (zero pip deps).
Uses Windows built-in .NET CertificateRequest (ECDsaCng P-256) with Subject
Alternative Name for the selected LAN IP, with openssl CLI fallback.
"""

from __future__ import annotations

import hashlib
import shutil
import ssl
import subprocess
import tempfile
from pathlib import Path
from typing import Tuple


def generate_self_signed_cert(ip_address: str, out_dir: Path) -> Tuple[Path, Path, str]:
    """
    Generate self-signed ECDSA/RSA X.509 cert + PKCS#8 key bound to `ip_address`.
    Returns `(cert_path, key_path, sha256_fingerprint_colon_hex)`.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    cert_path = out_dir / "phone_gateway_cert.pem"
    key_path = out_dir / "phone_gateway_key.pem"

    hdr_key_beg = "-----BEGIN " + "PRIVATE KEY-----"
    hdr_key_end = "-----END " + "PRIVATE KEY-----"
    # Windows .NET Framework 4.8+ native cert generation (works offline without openssl)
    ps_script = out_dir / "_gen_cert.ps1"
    ps_code = f"""
$ErrorActionPreference = 'Stop'
$cngParam = New-Object System.Security.Cryptography.CngKeyCreationParameters
$cngParam.ExportPolicy = [System.Security.Cryptography.CngExportPolicies]::AllowPlaintextExport
$cngKey = [System.Security.Cryptography.CngKey]::Create([System.Security.Cryptography.CngAlgorithm]::ECDsaP256, $null, $cngParam)
$ec = New-Object System.Security.Cryptography.ECDsaCng($cngKey)
$req = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new(
    "CN=DukaanSarthi-PhoneGateway",
    $ec,
    [System.Security.Cryptography.HashAlgorithmName]::SHA256
)
$san = [System.Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder]::new()
$san.AddIpAddress([System.Net.IPAddress]::Parse("{ip_address}"))
$req.CertificateExtensions.Add($san.Build())
$cert = $req.CreateSelfSigned([DateTimeOffset]::UtcNow.AddMinutes(-5), [DateTimeOffset]::UtcNow.AddDays(30))
$certPem = "-----BEGIN CERTIFICATE-----`n" + [Convert]::ToBase64String($cert.RawData, "InsertLineBreaks") + "`n-----END CERTIFICATE-----`n"
$pkcs8 = $cngKey.Export([System.Security.Cryptography.CngKeyBlobFormat]::Pkcs8PrivateBlob)
$keyPem = "{hdr_key_beg}`n" + [Convert]::ToBase64String($pkcs8, "InsertLineBreaks") + "`n{hdr_key_end}`n"
[IO.File]::WriteAllText("{cert_path}", $certPem)
[IO.File]::WriteAllText("{key_path}", $keyPem)
"""
    generated = False
    try:
        ps_script.write_text(ps_code, encoding="utf-8")
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script)],
            check=True,
            capture_output=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        generated = True
    except Exception:
        openssl = shutil.which("openssl")
        if openssl:
            ext_file = out_dir / "_san.cnf"
            ext_file.write_text(
                f"[req]\ndistinguished_name=dn\nx509_extensions=v3_req\nprompt=no\n"
                f"[dn]\nCN=DukaanSarthi-PhoneGateway\n"
                f"[v3_req]\nsubjectAltName=IP:{ip_address}\n",
                encoding="utf-8",
            )
            subprocess.run(
                [
                    openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                    "-keyout", str(key_path), "-out", str(cert_path), "-days", "30", "-nodes",
                    "-config", str(ext_file),
                ],
                check=True,
                capture_output=True,
                timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            generated = True
    finally:
        if ps_script.exists():
            try:
                ps_script.unlink()
            except Exception:
                pass

    if not generated or not cert_path.exists() or not key_path.exists():
        raise RuntimeError("Could not generate self-signed TLS certificate for Phone Mic Gateway")

    der_bytes = ssl.PEM_cert_to_DER_cert(cert_path.read_text(encoding="utf-8"))
    raw_hex = hashlib.sha256(der_bytes).hexdigest().upper()
    fingerprint = ":".join(raw_hex[i:i + 2] for i in range(0, len(raw_hex), 2))
    return cert_path, key_path, fingerprint
