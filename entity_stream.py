"""
Iteración Entity List (Source 2): controlador desde la lista → m_hPlayerPawn → resolución del Pawn → datos solo en el Pawn.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Iterator

import pymem

from spatial_framework.memory_engine import (
    safe_read_bytes,
    safe_read_f32,
    safe_read_i32,
    safe_read_u32,
    safe_read_u64,
)
from spatial_framework.projection import Vector3


@dataclass(frozen=True)
class EntityLayout:
    """Offsets del dumper (client_dll): handle en Controller; origen/salud/equipo en Pawn."""

    offset_m_h_player_pawn: int
    offset_m_v_old_origin: int
    offset_m_i_health: int
    offset_m_i_team_num: int


@dataclass(frozen=True)
class EntitySnapshot:
    position: Vector3
    health: int
    team_id: int
    remote_address: int


def resolve_entity_by_index(
    pm: pymem.Pymem, list_base: int, index: int
) -> int | None:
    """Resuelve un índice de entidad (0..0x7FFE) a puntero de la lista anidada."""
    try:
        idx = index & 0x7FFF
        entry_index = (idx & 0x7FFF) >> 9
        chunk_address = list_base + (8 * entry_index) + 16
        entry_ptr = safe_read_u64(pm, chunk_address)
        if entry_ptr is None or entry_ptr == 0:
            return None
        entity = entry_ptr + 120 * (idx & 0x1FF)
        return entity if entity != 0 else None
    except Exception:
        return None


def resolve_pawn_from_controller_handle(
    pm: pymem.Pymem, list_base: int, pawn_handle: int
) -> int | None:
    """CHandle (uint32): índice en bits bajos → misma resolución que la EntityList."""
    if pawn_handle == 0 or pawn_handle == 0xFFFFFFFF:
        return None
    idx = pawn_handle & 0x7FFF
    return resolve_entity_by_index(pm, list_base, idx)


def _safe_read_vec3(pm: pymem.Pymem, address: int) -> Vector3 | None:
    raw = safe_read_bytes(pm, address, 12)
    if raw is None:
        return None
    try:
        x, y, z = struct.unpack("<3f", raw)
        return Vector3(x, y, z)
    except struct.error:
        return None


def iter_entities_stride(
    pm: pymem.Pymem,
    list_base: int,
    max_entities: int,
    layout: EntityLayout,
    *,
    local_pawn_ptr: int | None = None,
) -> Iterator[EntitySnapshot]:
    """
    Por cada índice i: puntero al Controller → m_hPlayerPawn (handle) → Pawn resuelto.
    m_vOldOrigin (Vector3, 12 B), m_iHealth y m_iTeamNum se leen solo desde el Pawn.
    """
    if list_base == 0:
        return
    if max_entities <= 0:
        return
    for i in range(1, max_entities + 1):
        try:
            controller_ptr = resolve_entity_by_index(pm, list_base, i)
            if controller_ptr is None or controller_ptr == 0:
                continue

            pawn_handle = safe_read_u32(
                pm, controller_ptr + layout.offset_m_h_player_pawn
            )
            pawn_ptr = resolve_pawn_from_controller_handle(
                pm, list_base, pawn_handle
            )
            if pawn_ptr is None or pawn_ptr == 0:
                continue
            if local_pawn_ptr and pawn_ptr == local_pawn_ptr:
                continue

            pos = _safe_read_vec3(
                pm, pawn_ptr + layout.offset_m_v_old_origin
            )
            hp = safe_read_i32(pm, pawn_ptr + layout.offset_m_i_health)
            team = safe_read_i32(pm, pawn_ptr + layout.offset_m_i_team_num)
            if pos is None or hp is None or team is None:
                continue

            yield EntitySnapshot(
                position=pos,
                health=hp,
                team_id=team,
                remote_address=pawn_ptr,
            )
        except Exception:
            continue


def read_view_matrix_bytes(pm: pymem.Pymem, address: int) -> bytes | None:
    """64 bytes: 16 floats column-major (dwViewMatrix)."""
    return safe_read_bytes(pm, address, 16 * 4)
