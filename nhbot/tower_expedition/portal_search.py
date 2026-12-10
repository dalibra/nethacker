"""Infer a portal's possible locations from the visible Amulet temperature messages."""

import re

import numpy as np
from scipy.ndimage import maximum_filter


class PortalSearch:
    def __init__(self, depth, shape):
        self.depth = depth
        self.yy, self.xx = np.indices(shape)
        self.area = self.xx > 0
        if depth == -2:
            # The public Plane of Air template places its sole exit in this rectangle.
            self.area &= (self.xx >= 57) & (self.yy >= 1) & (self.yy <= 19)
        self.possible = self.area.copy()
        self.visits = np.zeros(shape, dtype=np.uint16)
        self.last_tick = None
        self.last_message = None
        self.samples = 0

    def visit(self, pos, tick, message):
        if self.last_tick != tick:
            if self.depth == -4 and self.last_tick is not None:
                # Water's portal travels with air bubbles. Each bubble moves at most one cell per axis per turn.
                # Expand the last measured region before incorporating a signal at the new turn.
                elapsed = max(0, min(tick - self.last_tick, 30))
                if elapsed:
                    self.possible = (
                        maximum_filter(
                            self.possible, size=2 * elapsed + 1, mode="constant"
                        )
                        & self.area
                    )
            self.last_tick = tick
            if self.visits[pos] < 65000:
                self.visits[pos] += 1
        self.possible[pos] = False
        if "amulet" not in message or "feel" not in message:
            return
        m = re.search(
            r"amulet of yendor[^.!?]*? feels? (hot|very warm|warm)[.!]", message
        )
        if m is None or (tick, pos, m[1]) == self.last_message:
            return
        self.last_message = (tick, pos, m[1])
        self.samples += 1
        low, high = {"hot": (0, 9), "very warm": (9, 64), "warm": (64, 144)}[m[1]]
        d2 = (self.yy - pos[0]) ** 2 + (self.xx - pos[1]) ** 2
        band = self.area & (low < d2) & (d2 <= high)
        new = self.possible & band
        # Stale location knowledge is recoverable, e.g. a water bubble can carry the hero and portal at once.
        self.possible = new if new.any() else band

    def target(self, distances, pos):
        reachable = distances > 0
        if not reachable.any() or not self.possible.any():
            return None
        # Walk on an unexplored possible portal when reachable. This both tests the tile and samples nearby cells.
        picks = reachable & self.possible
        pts = np.argwhere(self.possible)
        cy, cx = np.mean(pts, axis=0)
        if not picks.any():
            picks = reachable
        travel = np.maximum(0, distances).astype(float)
        # With a heat measurement the remaining area is small. Without one, sweep toward the portal rectangle.
        score = (
            travel
            + 0.16 * (abs(self.yy - cy) + abs(self.xx - cx))
            + 10 * np.minimum(30, self.visits)
        )
        if not (reachable & self.possible).any():
            score = (
                0.16 * travel
                + abs(self.yy - cy)
                + abs(self.xx - cx)
                + 10 * np.minimum(30, self.visits)
            )
        score[~picks] = np.inf
        pt = np.unravel_index(np.argmin(score), score.shape)
        return tuple(map(int, pt)) if np.isfinite(score[pt]) else None
