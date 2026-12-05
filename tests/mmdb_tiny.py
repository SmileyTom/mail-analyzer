"""A tiny MaxMind DB writer for tests: IPv4 networks → records.

Just enough of the format (https://maxmind.github.io/MaxMind-DB/) to build
synthetic country and ASN databases – no real data in the repository.
"""

from __future__ import annotations

import ipaddress
import struct


class U16(int):
    pass


class U32(int):
    pass


class U64(int):
    pass


def _ctrl(t: int, size: int, ext: int | None = None) -> bytes:
    head = (t << 5) if ext is None else 0
    if size < 29:
        out = bytes([head | size])
        rest = b""
    elif size < 285:
        out, rest = bytes([head | 29]), bytes([size - 29])
    else:
        s = size - 285
        out, rest = bytes([head | 30]), bytes([s >> 8, s & 0xFF])
    if ext is not None:
        out += bytes([ext - 7])
    return out + rest


def _uint(value: int, t: int | None, ext: int | None = None) -> bytes:
    raw = value.to_bytes((value.bit_length() + 7) // 8, "big") if value else b""
    return _ctrl(t or 0, len(raw), ext) + raw


def encode(v) -> bytes:
    if isinstance(v, bool):
        return _ctrl(0, int(v), 14)
    if isinstance(v, U16):
        return _uint(int(v), 5)
    if isinstance(v, U64):
        return _uint(int(v), None, 9)
    if isinstance(v, int):
        return _uint(int(v), 6)          # uint32
    if isinstance(v, float):
        return _ctrl(3, 8) + struct.pack(">d", v)
    if isinstance(v, str):
        b = v.encode()
        return _ctrl(2, len(b)) + b
    if isinstance(v, dict):
        return _ctrl(7, len(v)) + b"".join(encode(str(k)) + encode(val) for k, val in v.items())
    if isinstance(v, (list, tuple)):
        return _ctrl(0, len(v), 11) + b"".join(encode(x) for x in v)
    raise TypeError(type(v))


def build(networks: list[tuple[str, dict]], db_type: str, build_epoch: int) -> bytes:
    root: dict = {}
    records: list[bytes] = []
    for cidr, rec in networks:
        net = ipaddress.ip_network(cidr)
        bits, plen = int(net.network_address), net.prefixlen
        node = root
        for i in range(plen):
            b = (bits >> (31 - i)) & 1
            if i == plen - 1:
                node[b] = ("data", len(records))
            else:
                node = node.setdefault(b, {})
        records.append(encode(rec))
    order, queue, ids = [], [root], {id(root): 0}
    while queue:
        n = queue.pop(0)
        order.append(n)
        for b in (0, 1):
            c = n.get(b)
            if isinstance(c, dict):
                ids[id(c)] = len(ids)
                queue.append(c)
    node_count = len(order)
    offsets, data = [], b""
    for r in records:
        offsets.append(len(data))
        data += r

    def value(child) -> int:
        if isinstance(child, dict):
            return ids[id(child)]
        if isinstance(child, tuple):
            return node_count + 16 + offsets[child[1]]
        return node_count                      # empty
    tree = b"".join(value(n.get(0)).to_bytes(3, "big") + value(n.get(1)).to_bytes(3, "big") for n in order)
    meta = {"node_count": U32(node_count), "record_size": U16(24), "ip_version": U16(4),
            "database_type": db_type, "languages": ["en"], "binary_format_major_version": U16(2),
            "binary_format_minor_version": U16(0), "build_epoch": U64(build_epoch),
            "description": {"en": "synthetic test data"}}
    return tree + b"\x00" * 16 + data + b"\xab\xcd\xefMaxMind.com" + encode(meta)


def country_db(entries: dict[str, str], build_epoch: int, db_type: str = "DBIP-Country-Lite") -> bytes:
    """{"203.0.113.0/24": "ES", …} – always with 8.8.8.8 (US) so the sample check passes."""
    nets = [("8.8.8.0/24", "US")] + list(entries.items())
    return build([(cidr, {"country": {"iso_code": code}}) for cidr, code in nets], db_type, build_epoch)


def asn_db(entries: dict[str, tuple[int, str]], build_epoch: int, db_type: str = "DBIP-ASN-Lite") -> bytes:
    nets = [("8.8.8.0/24", (15169, "Google LLC"))] + list(entries.items())
    return build([(cidr, {"autonomous_system_number": n, "autonomous_system_organization": org})
                  for cidr, (n, org) in nets], db_type, build_epoch)
