#!/usr/bin/env python3
"""Decode the useful module/thread/register data from a Vita PSP2 core dump."""

from __future__ import annotations

import argparse
import gzip
import struct
from dataclasses import dataclass
from pathlib import Path


def u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def c_string(data: bytes, offset: int) -> str:
    return data[offset:].split(b"\0", 1)[0].decode("utf-8", "replace")


def align4(value: int) -> int:
    return (value + 3) & ~3


@dataclass
class Segment:
    start: int
    size: int
    attributes: int
    alignment: int


@dataclass
class Module:
    name: str
    uid: int
    segments: list[Segment]


@dataclass
class Thread:
    name: str
    uid: int
    status: int
    stop_reason: int
    pc: int
    registers: list[int] | None = None
    fault_registers: dict[str, int] | None = None


@dataclass
class LoadSegment:
    address: int
    data: bytes


class VitaCore:
    def __init__(self, path: Path):
        raw = path.read_bytes()
        self.data = gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw
        if self.data[:4] != b"\x7fELF" or self.data[4:6] != b"\x01\x01":
            raise ValueError("core is not a little-endian ELF32 file")
        self.notes: dict[str, bytes] = {}
        self.loads: list[LoadSegment] = []
        self._read_program_headers()
        self.modules = self._read_modules()
        self.threads = self._read_threads()
        self._read_registers()
        self.tty_output = self._read_tty()

    def _read_program_headers(self) -> None:
        ph_offset = u32(self.data, 28)
        ph_size = u16(self.data, 42)
        ph_count = u16(self.data, 44)
        for index in range(ph_count):
            offset = ph_offset + index * ph_size
            kind, file_offset, vaddr, _paddr, file_size, _mem_size, _flags, _align = (
                struct.unpack_from("<IIIIIIII", self.data, offset)
            )
            payload = self.data[file_offset : file_offset + file_size]
            if kind == 1:
                self.loads.append(LoadSegment(vaddr, payload))
            elif kind == 4:
                self._read_notes(payload)

    def _read_notes(self, data: bytes) -> None:
        offset = 0
        while offset + 12 <= len(data):
            name_size, desc_size, _note_type = struct.unpack_from("<III", data, offset)
            offset += 12
            name = data[offset : offset + name_size].rstrip(b"\0").decode(
                "ascii", "replace"
            )
            offset += align4(name_size)
            description = data[offset : offset + desc_size]
            offset += align4(desc_size)
            if name:
                self.notes[name] = description

    def _read_modules(self) -> list[Module]:
        data = self.notes["MODULE_INFO"]
        modules: list[Module] = []
        count = u32(data, 4)
        offset = 8
        for _index in range(count):
            header = data[offset : offset + 0x50]
            offset += 0x50
            segment_count = u32(header, 0x4C)
            segments = []
            for _segment_index in range(segment_count):
                segment = data[offset : offset + 0x14]
                offset += 0x14
                segments.append(
                    Segment(
                        start=u32(segment, 8),
                        size=u32(segment, 12),
                        attributes=u32(segment, 4),
                        alignment=u32(segment, 16),
                    )
                )
            offset += 0x10
            modules.append(Module(c_string(header, 0x24), u32(header, 4), segments))
        return modules

    def _read_threads(self) -> list[Thread]:
        data = self.notes["THREAD_INFO"]
        threads = []
        count = u32(data, 4)
        offset = 8
        for _index in range(count):
            size = u32(data, offset)
            record = data[offset : offset + size]
            threads.append(
                Thread(
                    name=c_string(record, 8),
                    uid=u32(record, 4),
                    status=u16(record, 0x30),
                    stop_reason=u32(record, 0x74),
                    pc=u32(record, 0x9C),
                )
            )
            offset += size
        return threads

    def _read_registers(self) -> None:
        by_uid = {thread.uid: thread for thread in self.threads}
        data = self.notes["THREAD_REG_INFO"]
        count = u32(data, 4)
        offset = 8
        for _index in range(count):
            size = u32(data, offset)
            record = data[offset : offset + size]
            uid = u32(record, 4)
            if uid in by_uid:
                by_uid[uid].registers = [u32(record, 8 + register * 4) for register in range(16)]
                if size >= 0x178:
                    by_uid[uid].fault_registers = {
                        "CPSR": u32(record, 0x48),
                        "IFSR": u32(record, 0x168),
                        "IFAR": u32(record, 0x16C),
                        "DFSR": u32(record, 0x170),
                        "DFAR": u32(record, 0x174),
                    }
            offset += size

    def _read_tty(self) -> str | None:
        data = self.notes.get("TTY_INFO")
        if data is None or len(data) < 12:
            return None
        length = u32(data, 8)
        if 12 + length > len(data):
            return None
        output = data[12 : 12 + length].rstrip(b"\0").decode("utf-8", "replace")
        return output or None

    def locate(self, address: int) -> str:
        for module in self.modules:
            for index, segment in enumerate(module.segments, start=1):
                if segment.start <= address < segment.start + segment.size:
                    return f"{module.name}@{index}+0x{address - segment.start:x}"
        return "unmapped"

    def read_memory(self, address: int, size: int) -> bytes | None:
        for segment in self.loads:
            if segment.address <= address and address + size <= segment.address + len(segment.data):
                offset = address - segment.address
                return segment.data[offset : offset + size]
        return None


STOP_REASONS = {
    0: "none",
    0x30002: "undefined instruction",
    0x30003: "prefetch abort",
    0x30004: "data abort",
    0x60080: "division by zero",
}

STATUSES = {1: "running", 8: "waiting", 16: "not started"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("dump", type=Path)
    parser.add_argument("--stack-words", type=int, default=32)
    args = parser.parse_args()
    core = VitaCore(args.dump)

    print("=== MODULES ===")
    for module in core.modules:
        ranges = ", ".join(
            f"0x{s.start:08x}-0x{s.start + s.size:08x}" for s in module.segments
        )
        print(f"{module.name} [0x{module.uid:08x}]: {ranges}")

    print("\n=== THREADS ===")
    for index, thread in enumerate(core.threads):
        reason = STOP_REASONS.get(thread.stop_reason, "unknown")
        status = STATUSES.get(thread.status, "unknown")
        print(
            f"{index}: {thread.name} [0x{thread.uid:08x}] {status}; "
            f"stop=0x{thread.stop_reason:x} ({reason}); "
            f"PC=0x{thread.pc:08x} ({core.locate(thread.pc)})"
        )

    for thread in core.threads:
        if not thread.stop_reason or thread.registers is None:
            continue
        registers = thread.registers
        print(f"\n=== CRASHED: {thread.name} ===")
        for index, value in enumerate(registers):
            name = {13: "SP", 14: "LR", 15: "PC"}.get(index, f"R{index}")
            print(f"{name:>2}=0x{value:08x} ({core.locate(value)})")
        if thread.fault_registers:
            print("\n=== FAULT REGISTERS ===")
            for name, value in thread.fault_registers.items():
                print(f"{name}=0x{value:08x} ({core.locate(value)})")
        sp = registers[13]
        print("\n=== STACK FROM SP ===")
        for index in range(args.stack_words):
            address = sp + index * 4
            raw = core.read_memory(address, 4)
            if raw is None:
                print(f"0x{address:08x}: unavailable")
                break
            value = u32(raw, 0)
            print(f"0x{address:08x}: 0x{value:08x} ({core.locate(value)})")
    if core.tty_output:
        print("\n=== TTY OUTPUT ===")
        print(core.tty_output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
