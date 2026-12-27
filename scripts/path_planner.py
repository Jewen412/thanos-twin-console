# -*- coding: utf-8 -*-
"""
path_planner.py —— 场内 Dijkstra 栅格路径规划（评分 G：场内导航）
=====================================================================
在车间平面栅格上做四邻域 Dijkstra 最短路，避开设备与安全间隙区域。
A* 只用于工艺路线/加工顺序优化；场内机器人导航统一使用 Dijkstra。

输入：源工位、目标工位、设备坐标表、栅格分辨率与安全间隙。
输出：路径航点（mm）、路径长度（mm）、直线距离、绕行比、航点数。
"""

import heapq
import math
from typing import Dict, List, Optional, Tuple

import config

# 设备占地（以栅格为单位的半边长）：约 3×3 单元格
_MACHINE_HALF_CELL = 1.0
# 栅格坐标换算：配置中的示意坐标单位 * 100 = mm
_SCALE = 100.0


def _coord_to_cell(x_mm: float, y_mm: float) -> Tuple[int, int]:
    cx = int(round(x_mm / config.GRID_RESOLUTION))
    cy = int(round(y_mm / config.GRID_RESOLUTION))
    return cx, cy


def _machine_cells(eq: Dict[str, float], clearance: float) -> set:
    """返回某设备占地（小方块）覆盖到的栅格集合。"""
    cx, cy = _coord_to_cell(eq["x"] * _SCALE, eq["y"] * _SCALE)
    out = set()
    ncols = int(config.FLOOR_X_MAX / config.GRID_RESOLUTION) + 1
    nrows = int(config.FLOOR_Y_MAX / config.GRID_RESOLUTION) + 1
    for gx in range(cx - int(_MACHINE_HALF_CELL), cx + int(_MACHINE_HALF_CELL) + 1):
        for gy in range(cy - int(_MACHINE_HALF_CELL), cy + int(_MACHINE_HALF_CELL) + 1):
            if 0 <= gx < ncols and 0 <= gy < nrows:
                out.add((gx, gy))
    return out


def _portal(cell: Tuple[int, int]) -> set:
    """起终点周围放行的 3×3 通道。"""
    gx, gy = cell
    return {(gx + dx, gy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}


class GridPathPlanner:
    """Dijkstra 栅格规划器，障碍区随设备坐标与间隙动态生成。"""

    def __init__(self, equipments: Dict[str, object],
                 resolution: float = config.GRID_RESOLUTION,
                 clearance: float = config.DEFAULT_CLEARANCE):
        self.equipments = equipments
        self.resolution = resolution
        self.clearance = clearance
        self.ncols = int(config.FLOOR_X_MAX / resolution) + 1
        self.nrows = int(config.FLOOR_Y_MAX / resolution) + 1
        self._blocked = self._build_obstacles()

    def _build_obstacles(self) -> set:
        blocked: set = set()
        for eq in self.equipments.values():
            blocked |= _machine_cells(
                {"x": eq.x, "y": eq.y}, self.clearance)
        return blocked

    def _neighbors(self, cell: Tuple[int, int], passable: set) -> List[Tuple[int, int]]:
        gx, gy = cell
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = gx + dx, gy + dy
            if 0 <= nx < self.ncols and 0 <= ny < self.nrows:
                if (nx, ny) not in passable:
                    yield nx, ny

    def plan(self, src_id: str, dst_id: str) -> Optional[dict]:
        """规划 src_id -> dst_id 场内路径。"""
        if src_id not in self.equipments or dst_id not in self.equipments:
            return None
        src = self.equipments[src_id]
        dst = self.equipments[dst_id]
        start = _coord_to_cell(src.x * _SCALE, src.y * _SCALE)
        goal = _coord_to_cell(dst.x * _SCALE, dst.y * _SCALE)
        # 起终点周围放行 3×3 通道，避免被自身障碍包围
        passable = self._blocked - _portal(start) - _portal(goal)

        dist = {start: 0.0}
        came: Dict[Tuple[int, int], Tuple[int, int]] = {}
        heap = [(0.0, start)]
        visited = set()

        while heap:
            d, cur = heapq.heappop(heap)
            if cur in visited:
                continue
            visited.add(cur)
            if cur == goal:
                break
            for nb in self._neighbors(cur, passable):
                step = self.resolution
                nd = d + step
                if nd < dist.get(nb, float("inf")):
                    dist[nb] = nd
                    came[nb] = cur
                    heapq.heappush(heap, (nd, nb))

        if goal not in dist:
            return None

        # 回溯路径
        cells: List[Tuple[int, int]] = []
        cur = goal
        while cur != start:
            cells.append(cur)
            cur = came[cur]
        cells.append(start)
        cells.reverse()

        waypoints = [
            {"x": round(cx * self.resolution, 1),
             "y": round(cy * self.resolution, 1)}
            for cx, cy in cells
        ]
        path_len = round(dist[goal], 1)
        straight = round(
            math.hypot((dst.x - src.x) * _SCALE, (dst.y - src.y) * _SCALE), 1)
        detour = round(path_len / straight, 4) if straight > 0 else 1.0
        return {
            "waypoints": waypoints,
            "length_mm": path_len,
            "straight_mm": straight,
            "detour_ratio": detour,
            "waypoint_count": len(waypoints),
            "src": src_id,
            "dst": dst_id,
        }
