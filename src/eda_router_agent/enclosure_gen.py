"""Parametric watertight binary-STL enclosure generator & manifold validator for SV7 PowerGuard."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import struct
from typing import Any

import numpy as np

from eda_router_agent.eda_generator import (
    SV7_MOUNTING_HOLES_MIL,
    SV7_PCB_BOARD_MIL,
    SV7_PCB_PLACEMENT,
)

MIL_TO_MM = 0.0254


@dataclass(frozen=True)
class STLValidationResult:
    """Topology and bounding-box audit result for a binary STL mesh."""

    path: str
    triangle_count: int
    vertex_count: int
    boundary_edges: int
    non_manifold_edges: int
    degenerate_triangles: int
    signed_volume_mm3: float
    bbox_min_mm: list[float]
    bbox_max_mm: list[float]
    dimensions_mm: list[float]
    within_jlc_100mm_cube: bool
    watertight_manifold: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialize validation report to a JSON-friendly dictionary."""
        return {
            "path": self.path,
            "triangleCount": self.triangle_count,
            "vertexCount": self.vertex_count,
            "boundaryEdges": self.boundary_edges,
            "nonManifoldEdges": self.non_manifold_edges,
            "degenerateTriangles": self.degenerate_triangles,
            "signedVolumeMm3": round(self.signed_volume_mm3, 3),
            "bboxMinMm": [round(v, 3) for v in self.bbox_min_mm],
            "bboxMaxMm": [round(v, 3) for v in self.bbox_max_mm],
            "dimensionsMm": [round(v, 3) for v in self.dimensions_mm],
            "withinJlc100mmCube": self.within_jlc_100mm_cube,
            "watertightManifold": self.watertight_manifold,
        }


class RectilinearSolidBuilder:
    """Exact CSG box-add/subtract builder using non-uniform grid boundary extraction."""

    def __init__(self) -> None:
        self._ops: list[tuple[bool, tuple[float, float, float, float, float, float]]] = []

    def add_box(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> None:
        """Add an axis-aligned solid cuboid."""
        if x1 > x0 and y1 > y0 and z1 > z0:
            self._ops.append((True, (float(x0), float(x1), float(y0), float(y1), float(z0), float(z1))))

    def subtract_box(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> None:
        """Carve an axis-aligned void out of existing geometry."""
        if x1 > x0 and y1 > y0 and z1 > z0:
            self._ops.append((False, (float(x0), float(x1), float(y0), float(y1), float(z0), float(z1))))

    def build_triangles(self) -> np.ndarray:
        """Evaluate CSG boxes on exact split coordinates and extract watertight outward triangles."""
        if not self._ops:
            return np.zeros((0, 3, 3), dtype=np.float32)

        xs = sorted({round(v, 4) for _, b in self._ops for v in (b[0], b[1])})
        ys = sorted({round(v, 4) for _, b in self._ops for v in (b[2], b[3])})
        zs = sorted({round(v, 4) for _, b in self._ops for v in (b[4], b[5])})

        nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1
        xm = np.array([(xs[i] + xs[i + 1]) * 0.5 for i in range(nx)])
        ym = np.array([(ys[j] + ys[j + 1]) * 0.5 for j in range(ny)])
        zm = np.array([(zs[k] + zs[k + 1]) * 0.5 for k in range(nz)])

        occ = np.zeros((nx, ny, nz), dtype=bool)
        for is_add, (x0, x1, y0, y1, z0, z1) in self._ops:
            mask = (
                ((xm > x0) & (xm < x1))[:, None, None]
                & ((ym > y0) & (ym < y1))[None, :, None]
                & ((zm > z0) & (zm < z1))[None, None, :]
            )
            if is_add:
                occ |= mask
            else:
                occ &= ~mask

        # Pad occupancy grid with False so outer shell faces extract uniformly.
        padded = np.pad(occ, 1, mode="constant", constant_values=False)
        tris: list[list[list[float]]] = []

        def emit_quad(p0: list[float], p1: list[float], p2: list[float], p3: list[float]) -> None:
            tris.append([p0, p1, p2])
            tris.append([p0, p2, p3])

        # Iterate occupied voxels and emit faces bordering empty voxels with outward CCW winding.
        for i in range(nx):
            x0, x1 = xs[i], xs[i + 1]
            for j in range(ny):
                y0, y1 = ys[j], ys[j + 1]
                for k in range(nz):
                    if not occ[i, j, k]:
                        continue
                    z0, z1 = zs[k], zs[k + 1]
                    pi, pj, pk = i + 1, j + 1, k + 1
                    # -X face (normal -1, 0, 0)
                    if not padded[pi - 1, pj, pk]:
                        emit_quad([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0])
                    # +X face (normal +1, 0, 0)
                    if not padded[pi + 1, pj, pk]:
                        emit_quad([x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1])
                    # -Y face (normal 0, -1, 0)
                    if not padded[pi, pj - 1, pk]:
                        emit_quad([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1])
                    # +Y face (normal 0, +1, 0)
                    if not padded[pi, pj + 1, pk]:
                        emit_quad([x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [x1, y1, z0])
                    # -Z face (normal 0, 0, -1)
                    if not padded[pi, pj, pk - 1]:
                        emit_quad([x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0])
                    # +Z face (normal 0, 0, +1)
                    if not padded[pi, pj, pk + 1]:
                        emit_quad([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1])

        return np.asarray(tris, dtype=np.float32)


def write_binary_stl(path: Path, triangles: np.ndarray, header_text: str = "SV7 PowerGuard Enclosure") -> None:
    """Write numpy `(N, 3, 3)` triangles to standard binary STL format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    v0 = triangles[:, 0, :]
    v1 = triangles[:, 1, :]
    v2 = triangles[:, 2, :]
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    normals = normals / norms

    with path.open("wb") as fh:
        fh.write(header)
        fh.write(struct.pack("<I", int(len(triangles))))
        for idx in range(len(triangles)):
            fh.write(struct.pack("<3f", *normals[idx]))
            fh.write(struct.pack("<3f", *v0[idx]))
            fh.write(struct.pack("<3f", *v1[idx]))
            fh.write(struct.pack("<3f", *v2[idx]))
            fh.write(struct.pack("<H", 0))


def read_binary_stl(path: Path) -> np.ndarray:
    """Read binary STL into `(N, 3, 3)` float32 triangle array."""
    data = path.read_bytes()
    tri_count = struct.unpack_from("<I", data, 80)[0]
    tris = np.zeros((tri_count, 3, 3), dtype=np.float32)
    offset = 84
    for idx in range(tri_count):
        vals = struct.unpack_from("<12fH", data, offset)
        tris[idx, 0] = vals[3:6]
        tris[idx, 1] = vals[6:9]
        tris[idx, 2] = vals[9:12]
        offset += 50
    return tris


def validate_stl_manifold(path: Path) -> STLValidationResult:
    """Verify binary STL topology: closed 2-manifold, zero boundary/non-manifold edges, positive volume."""
    tris = read_binary_stl(path)
    if len(tris) == 0 or not np.isfinite(tris).all():
        raise ValueError(f"Invalid or empty STL mesh: {path}")

    # Quantize vertex coordinates to 1e-4 mm so shared grid vertices merge cleanly.
    def vkey(pt: np.ndarray) -> tuple[int, int, int]:
        return (int(round(float(pt[0]) * 10000)), int(round(float(pt[1]) * 10000)), int(round(float(pt[2]) * 10000)))

    directed_edges: Counter[tuple[tuple[int, int, int], tuple[int, int, int]]] = Counter()
    undirected_edges: Counter[tuple[tuple[int, int, int], tuple[int, int, int]]] = Counter()
    unique_verts: set[tuple[int, int, int]] = set()
    degen = 0

    for tri in tris:
        v0, v1, v2 = tri[0], tri[1], tri[2]
        area2 = float(np.linalg.norm(np.cross(v1 - v0, v2 - v0)))
        if area2 < 1e-8:
            degen += 1
        k0, k1, k2 = vkey(v0), vkey(v1), vkey(v2)
        unique_verts.update((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            directed_edges[(a, b)] += 1
            undirected_edges[(min(a, b), max(a, b))] += 1

    boundary_edges = sum(1 for (a, b), cnt in directed_edges.items() if directed_edges.get((b, a), 0) != cnt)
    non_manifold_edges = sum(1 for cnt in undirected_edges.values() if cnt != 2)

    # Signed volume of closed mesh via divergence theorem.
    v0 = tris[:, 0, :].astype(np.float64)
    v1 = tris[:, 1, :].astype(np.float64)
    v2 = tris[:, 2, :].astype(np.float64)
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)

    flat = tris.reshape(-1, 3)
    bmin = flat.min(axis=0).tolist()
    bmax = flat.max(axis=0).tolist()
    dims = (flat.max(axis=0) - flat.min(axis=0)).tolist()
    within_cube = all(0.0 < d <= 100.0 for d in dims)
    watertight = (
        boundary_edges == 0
        and non_manifold_edges == 0
        and degen == 0
        and signed_vol > 0.0
    )

    return STLValidationResult(
        path=str(path).replace("\\", "/"),
        triangle_count=int(len(tris)),
        vertex_count=len(unique_verts),
        boundary_edges=boundary_edges,
        non_manifold_edges=non_manifold_edges,
        degenerate_triangles=degen,
        signed_volume_mm3=signed_vol,
        bbox_min_mm=bmin,
        bbox_max_mm=bmax,
        dimensions_mm=dims,
        within_jlc_100mm_cube=within_cube,
        watertight_manifold=watertight,
    )


def _pcb_feature_coords_mm() -> dict[str, Any]:
    """Derive exact PCB millimeter envelope and feature centers from `eda_generator` truth."""
    bw_mm = round(SV7_PCB_BOARD_MIL[0] * MIL_TO_MM, 2)
    bh_mm = round(SV7_PCB_BOARD_MIL[1] * MIL_TO_MM, 2)

    def to_mm(x_mil: float, y_mil: float) -> tuple[float, float]:
        # Map EasyEDA PCB coords (0..bw, 0..-bh) into right-handed (0..bw_mm, 0..bh_mm)
        return round(x_mil * MIL_TO_MM, 2), round((SV7_PCB_BOARD_MIL[1] + y_mil) * MIL_TO_MM, 2)

    feats: dict[str, tuple[float, float]] = {}
    for p in SV7_PCB_PLACEMENT:
        feats[p.designator] = to_mm(p.x, p.y)

    holes = [to_mm(hx, hy) for hx, hy in SV7_MOUNTING_HOLES_MIL]
    return {"board_w": bw_mm, "board_h": bh_mm, "features": feats, "holes": holes}


def build_unibody_slide_enclosure() -> np.ndarray:
    """Single-piece slide-in enclosure (1 STL file, ideal for JLC 3DP single-part free coupon)."""
    cfg = _pcb_feature_coords_mm()
    bw, bh = cfg["board_w"], cfg["board_h"]
    feats = cfg["features"]

    # Outer envelope: 2.0mm walls + 0.4mm side clearance around 55x36mm PCB.
    wall = 2.0
    clear_xy = 0.4
    x_min = -wall - 0.5
    x_max = bw + clear_xy + wall
    y_min = -clear_xy - wall
    y_max = bh + clear_xy + wall
    z_min = -4.2  # 2.0mm floor + 2.2mm under-PCB solder pin clearance
    z_max = 11.4  # PCB top Z=1.6 + 7.8mm component headroom + 2.0mm roof

    b = RectilinearSolidBuilder()
    b.add_box(x_min, x_max, y_min, y_max, z_min, z_max)

    # Carve main internal cavity, leaving 2.0mm outer walls and a 1.6mm step for PCB rails.
    # Lower cavity under PCB (-2.2..0.0) narrower than PCB slot so PCB rests cleanly on side shelves.
    b.subtract_box(-0.5, bw + clear_xy, 1.8, bh - 1.8, -2.2, 0.0)
    # PCB slot + upper component cavity (0.0..9.4) spans full internal width (-clear_xy .. bh+clear_xy).
    b.subtract_box(-0.5, bw + clear_xy, -clear_xy, bh + clear_xy, 0.0, 9.4)

    # Right end slide-in opening (X = bw+clear_xy .. x_max) so PCB slides in and J2/J3 cables exit freely.
    b.subtract_box(bw + clear_xy - 0.2, x_max + 0.2, 2.0, bh - 2.0, 0.0, 9.2)

    # Left wall USB Type-C port cutout aligned with J1 center.
    _, j1_y = feats["J1"]
    b.subtract_box(x_min - 0.2, -0.4, j1_y - 5.6, j1_y + 5.6, 1.2, 5.8)

    # Roof cutouts aligned to SW2 (BOOT), SW1 (MODE), and LED1 (Status LED window).
    for key, half_w in (("SW2", 3.2), ("SW1", 3.2), ("LED1", 2.0)):
        fx, fy = feats[key]
        b.subtract_box(fx - half_w, fx + half_w, fy - half_w, fy + half_w, 9.2, z_max + 0.2)

    return b.build_triangles()


def build_two_piece_enclosure() -> tuple[np.ndarray, np.ndarray]:
    """Optional two-piece screwed enclosure aligned to PCB corners and M2 mounting holes."""
    cfg = _pcb_feature_coords_mm()
    bw, bh = cfg["board_w"], cfg["board_h"]
    feats = cfg["features"]
    holes = cfg["holes"]

    wall = 2.0
    clear_xy = 0.5
    x_min, x_max = -wall - clear_xy, bw + clear_xy + wall
    y_min, y_max = -clear_xy - wall, bh + clear_xy + wall
    split_z = 5.4  # Split plane through upper enclosure wall

    # Bottom tray: floor at z=-4.4..-2.4, PCB mounts on Z=0 bosses, walls up to split_z.
    bot = RectilinearSolidBuilder()
    bot.add_box(x_min, x_max, y_min, y_max, -4.4, split_z)
    bot.subtract_box(-clear_xy, bw + clear_xy, -clear_xy, bh + clear_xy, -2.4, split_z + 0.2)

    # Corner M2 standoffs supporting the PCB bottom at Z=0.0, with central 2.0mm pilot holes.
    for hx, hy in holes:
        bot.add_box(hx - 2.6, hx + 2.6, hy - 2.6, hy + 2.6, -2.5, 0.0)
        bot.subtract_box(hx - 1.0, hx + 1.0, hy - 1.0, hy + 1.0, -3.2, 0.1)

    # USB Type-C cutout in left wall & cable exit slot on right wall.
    _, j1_y = feats["J1"]
    bot.subtract_box(x_min - 0.2, 0.0, j1_y - 5.6, j1_y + 5.6, 1.2, split_z + 0.2)
    bot.subtract_box(bw + clear_xy - 0.1, x_max + 0.2, 6.0, bh - 6.0, 2.0, split_z + 0.2)

    # Top lid: overlaps from split_z to z=11.6 with corner bosses and tactile/LED windows.
    top = RectilinearSolidBuilder()
    top.add_box(x_min, x_max, y_min, y_max, split_z, 11.6)
    top.subtract_box(-clear_xy, bw + clear_xy, -clear_xy, bh + clear_xy, split_z - 0.2, 9.6)
    # Right side upper half of cable notch
    top.subtract_box(bw + clear_xy - 0.1, x_max + 0.2, 6.0, bh - 6.0, split_z - 0.2, 8.8)

    # Corner tie-down columns from Z=1.7 to 9.7 aligned to M2 holes (with through hole to top).
    for hx, hy in holes:
        top.add_box(hx - 2.6, hx + 2.6, hy - 2.6, hy + 2.6, 1.8, 9.7)
        top.subtract_box(hx - 1.15, hx + 1.15, hy - 1.15, hy + 1.15, 1.7, 11.8)

    for key, half_w in (("SW2", 3.2), ("SW1", 3.2), ("LED1", 2.0)):
        fx, fy = feats[key]
        top.subtract_box(fx - half_w, fx + half_w, fy - half_w, fy + half_w, 9.4, 11.8)

    return bot.build_triangles(), top.build_triangles()


def _render_enclosure_preview(
    unibody_tris: np.ndarray,
    bottom_tris: np.ndarray,
    top_tris: np.ndarray,
    out_png: Path,
) -> None:
    """Render clean multi-view 3D preview PNG of the generated enclosures."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    fig = plt.figure(figsize=(13, 6.2), dpi=160)
    panels = [
        ("单件免拼单保护壳 (推荐免费3D打印)", unibody_tris, "#2b6cb0", (28, -52)),
        ("双半螺丝外壳组装预览 (底壳+顶盖)", np.concatenate([bottom_tris, top_tris], axis=0), "#1f7a8c", (26, -42)),
    ]
    for idx, (title, tris, color, elev_azim) in enumerate(panels, start=1):
        ax = fig.add_subplot(1, 2, idx, projection="3d")
        coll = Poly3DCollection(tris, facecolor=color, edgecolor="#0b1d33", linewidths=0.22, alpha=0.88)
        ax.add_collection3d(coll)
        pts = tris.reshape(-1, 3)
        ax.set_xlim(float(pts[:, 0].min()) - 2, float(pts[:, 0].max()) + 2)
        ax.set_ylim(float(pts[:, 1].min()) - 2, float(pts[:, 1].max()) + 2)
        ax.set_zlim(float(pts[:, 2].min()) - 6, float(pts[:, 2].max()) + 6)
        ax.set_box_aspect([
            float(pts[:, 0].max() - pts[:, 0].min()) + 4,
            float(pts[:, 1].max() - pts[:, 1].min()) + 4,
            float(pts[:, 2].max() - pts[:, 2].min()) + 12,
        ])
        ax.view_init(elev=elev_azim[0], azim=elev_azim[1])
        ax.set_xlabel("X (mm)")
        ax.set_ylabel("Y (mm)")
        ax.set_zlabel("Z (mm)")
        ax.set_title(title, fontsize=11, pad=10)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(out_png, dpi=160)
    plt.close(fig)


def generate_sv7_enclosures(out_dir: Path) -> dict[str, Any]:
    """Generate watertight binary STL enclosures + validation report + preview image."""
    out_dir.mkdir(parents=True, exist_ok=True)

    unibody_path = out_dir / "sv7_case_unibody.stl"
    bottom_path = out_dir / "sv7_case_bottom.stl"
    top_path = out_dir / "sv7_case_top.stl"
    preview_path = out_dir / "sv7_case_preview.png"

    unibody_tris = build_unibody_slide_enclosure()
    bottom_tris, top_tris = build_two_piece_enclosure()

    write_binary_stl(unibody_path, unibody_tris, "SV7 PowerGuard V2 Unibody Slide Case")
    write_binary_stl(bottom_path, bottom_tris, "SV7 PowerGuard V2 Bottom Case")
    write_binary_stl(top_path, top_tris, "SV7 PowerGuard V2 Top Lid")

    validations = [
        validate_stl_manifold(unibody_path).to_dict(),
        validate_stl_manifold(bottom_path).to_dict(),
        validate_stl_manifold(top_path).to_dict(),
    ]
    _render_enclosure_preview(unibody_tris, bottom_tris, top_tris, preview_path)

    report = {
        "pcbDimensionsMm": [
            round(SV7_PCB_BOARD_MIL[0] * MIL_TO_MM, 2),
            round(SV7_PCB_BOARD_MIL[1] * MIL_TO_MM, 2),
        ],
        "recommendedSinglePartForFree3DP": str(unibody_path).replace("\\", "/"),
        "previewImage": str(preview_path).replace("\\", "/"),
        "allWatertightManifold": all(v["watertightManifold"] for v in validations),
        "allWithin100mmCube": all(v["withinJlc100mmCube"] for v in validations),
        "stlModels": validations,
    }
    (out_dir / "enclosure_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report
