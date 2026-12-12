"""把成片加密成 .bin。文件格式和 comfyui-videocrypt 的 VideoEncrypt 逐字节一致，现有解密端不用改。

    [算法名 16 字节][salt 16 字节][AES-GCM: nonce 16 + tag 16 + 密文 | AES-CBC: iv 16 + 密文]
    明文 = [容器名 16 字节，如 "MP4"] + 视频文件内容
    文件密钥 = HMAC-SHA256(SHA256(key), salt)
"""
import hashlib
import hmac
import os
from pathlib import Path

ALGORITHMS = ("AES-GCM", "AES-CBC")
HEADER_BYTES = 16
SALT_BYTES = 16


def encrypt_file(source: Path, target: Path, key: str, algorithm: str = "AES-GCM", container: str = "MP4") -> None:
    """source 加密写到 target；先写临时文件再改名，失败不留半截文件。"""
    if not key:
        raise ValueError("加密必须提供 key")
    if algorithm not in ALGORITHMS:
        raise ValueError(f"algorithm 只支持 {list(ALGORITHMS)}，收到 {algorithm!r}")
    try:
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import pad
    except ImportError as exc:
        raise RuntimeError("加密输出需要 pycryptodome：pip install pycryptodome") from exc

    master_key = hashlib.sha256(key.encode()).digest()
    salt = os.urandom(SALT_BYTES)
    file_key = hmac.new(master_key, salt, hashlib.sha256).digest()
    plain = container.ljust(HEADER_BYTES).encode("utf-8") + Path(source).read_bytes()

    parts: tuple[bytes, ...]
    if algorithm == "AES-CBC":
        cbc = AES.new(file_key, AES.MODE_CBC)
        parts = (cbc.iv, cbc.encrypt(pad(plain, AES.block_size)))
    else:
        gcm = AES.new(file_key, AES.MODE_GCM)
        encrypted, tag = gcm.encrypt_and_digest(plain)
        parts = (gcm.nonce, tag, encrypted)

    target = Path(target)
    partial = target.with_name(f".{target.name}.part")
    try:
        with open(partial, "wb") as handle:
            handle.write(algorithm.ljust(HEADER_BYTES).encode("utf-8"))
            handle.write(salt)
            handle.writelines(parts)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
