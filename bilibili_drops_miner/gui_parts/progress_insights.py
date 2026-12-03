"""Local, read-only interpretation of task API samples; never makes requests."""
from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class _Track:
    name: str
    current: float
    target: float
    changed_at: float
    gain: float = 0
    completed: bool = False
    claimed: bool = False
    resets: int = 0
    samples: deque = field(default_factory=lambda: deque(maxlen=60))


def _number(value) -> float | None:
    try:
        value = float(value)
        return value if math.isfinite(value) and value >= 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


class ProgressInsights:
    """Single UI-thread session. Keys/context are deliberately excluded from reports."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.active = False
        self.started: float | None = None
        self.ended: float | None = None
        self.last_success: float | None = None
        self.failures = 0
        self.successes = 0
        self.consecutive_failures = 0
        self.missing = 0
        self.tracks: dict[tuple[str, str], _Track] = {}
        self.present: set[tuple[str, str]] = set()

    def start(self) -> None:
        self.__init__(self.clock)
        self.active = True
        self.started = self.clock()

    def stop(self) -> None:
        if self.active:
            self.ended = self.clock()
            self.active = False

    def observe(self, progresses: list | None, expected_ids: list[str], interval: int) -> None:
        if not self.active:
            return
        if progresses is None:
            self.failures += 1
            self.consecutive_failures += 1
            return
        now = self.clock()
        interrupted = self.consecutive_failures > 0 or (
            self.last_success is not None
            and now - self.last_success > max(90, interval * 2)
        )
        self.last_success = now
        self.successes += 1
        self.consecutive_failures = 0
        previous_present = self.present
        self.present = set()
        returned = set()
        invalid = 0
        for task in progresses:
            parent = str(task.task_id)
            if parent not in expected_ids:
                continue
            returned.add(parent)
            points = task.check_points or [task]
            for index, point in enumerate(points):
                key = (parent, str(getattr(point, "sid", "") or index))
                current, target = _number(point.cur_value), _number(point.limit_value)
                if current is None or target is None:
                    invalid += 1
                    continue
                self.present.add(key)
                name = str(getattr(point, "alias", "") or task.task_name)[:100]
                track = self.tracks.get(key)
                if track is None:
                    track = self.tracks[key] = _Track(name, current, target, now)
                elif target != track.target or current < track.current:
                    # Activity/day reset: old velocity and baseline no longer apply.
                    track.samples.clear()
                    track.gain = 0
                    track.changed_at = now
                    track.resets += 1
                elif interrupted or key not in previous_present:
                    track.samples.clear()
                    track.changed_at = now
                else:
                    delta = current - track.current
                    track.gain += delta
                    if delta > 0:
                        track.changed_at = now
                track.name, track.current, track.target = name, current, target
                track.claimed = point.status == 6
                track.completed = track.claimed or bool(point.is_completed)
                if not track.samples or now > track.samples[-1][0]:
                    track.samples.append((now, current))
                while len(track.samples) > 1 and now - track.samples[0][0] > 900:
                    track.samples.popleft()
        self.missing = len(set(expected_ids) - returned) + invalid
        # Bound memory to the current response, never accumulate retired activity IDs.
        self.tracks = {key: track for key, track in self.tracks.items() if key in self.present}

    def snapshot(self, interval: int = 30) -> dict:
        now = self.ended if self.ended is not None else self.clock()
        age = None if self.last_success is None else max(0, now - self.last_success)
        stale = age is not None and age > max(90, interval * 2)
        rows = []
        for track in self.tracks.values():
            eta = None
            if track.claimed:
                state = "claimed"
            elif track.completed:
                state = "complete"
            elif self.consecutive_failures or stale:
                state = "unavailable"
            elif track.target <= 0:
                state = "unknown"
            elif now - track.changed_at >= max(300, interval * 3):
                state = "stalled"
            elif len(track.samples) >= 3 and track.samples[-1][0] - track.samples[0][0] >= 60:
                elapsed = track.samples[-1][0] - track.samples[0][0]
                delta = track.samples[-1][1] - track.samples[0][1]
                state = "progressing" if delta > 0 else "sampling"
                if delta > 0:
                    rate = delta / elapsed
                    estimate = max(0, track.target - track.current) / rate if rate > 0 else math.inf
                    if math.isfinite(estimate):
                        eta = math.ceil(estimate)
            else:
                state = "sampling"
            rows.append(dict(name=track.name, current=track.current, target=track.target,
                             gain=track.gain, state=state, eta_seconds=eta, resets=track.resets))
        if self.started is None:
            state = "idle"
        elif self.consecutive_failures or stale:
            state = "unavailable"
        elif self.last_success is None:
            state = "unavailable" if now - self.started > max(90, interval * 2) else "waiting"
        elif self.missing or not rows:
            state = "partial"
        elif all(row["state"] in {"complete", "claimed"} for row in rows):
            state = "complete"
        elif any(row["state"] == "stalled" for row in rows):
            state = "stalled"
        elif any(row["state"] == "progressing" for row in rows):
            state = "progressing"
        else:
            state = "sampling"
        etas = [row["eta_seconds"] for row in rows if row["eta_seconds"] is not None]
        return dict(state=state, active=self.active,
                    elapsed_seconds=0 if self.started is None else int(max(0, now - self.started)),
                    last_success_age_seconds=None if age is None else int(age),
                    successful_refreshes=self.successes, failed_refreshes=self.failures,
                    missing_targets=self.missing, next_eta_seconds=min(etas) if etas else None,
                    rows=rows)

    def export_report(self, interval: int = 30) -> dict:
        report = self.snapshot(interval)
        # Strict allowlist: no Cookie, UID, room/task IDs, raw names, URLs or exceptions.
        report["rows"] = [dict(target_number=i, **{
            key: row[key] for key in ("current", "target", "gain", "state", "eta_seconds", "resets")
        }) for i, row in enumerate(report["rows"], 1)]
        return dict(schema_version=1, **report)


STATE_LABELS = {
    "idle": "启动后观察平台实际进度",
    "waiting": "等待首次任务刷新",
    "no_targets": "未设置任务 ID，无法观察任务实际进度",
    "sampling": "采样中，暂不推算完成时间",
    "progressing": "平台进度正在增长",
    "unavailable": "数据不可用：刷新失败或已过期，不判定为挂机无效",
    "partial": "任务数据不完整，请核对任务 ID 与活动日期",
    "stalled": "部分目标持续无增长：请到官方直播页核对活动、账号及手动任务",
    "complete": "当前目标均已完成（不等于奖励已领取）",
    "claimed": "已领取",
    "unknown": "缺少有效目标值，无法估算",
}


def insight_summary(snapshot: dict) -> str:
    prefix = "进度哨兵" if snapshot["active"] else "进度哨兵 · 已停止" if snapshot["state"] != "idle" else "进度哨兵"
    text = f"{prefix}：{STATE_LABELS[snapshot['state']]}"
    eta = snapshot["next_eta_seconds"]
    if eta is not None:
        text += f"；已可估算目标中，最近约 {max(1, math.ceil(eta / 60))} 分钟达标"
    return text


def insight_details(snapshot: dict) -> str:
    age = snapshot["last_success_age_seconds"]
    lines = [insight_summary(snapshot),
             f"观察 {snapshot['elapsed_seconds']} 秒 · 刷新成功 {snapshot['successful_refreshes']} 次 / 失败 {snapshot['failed_refreshes']} 次",
             ("尚无成功响应" if age is None else f"最近成功响应：{age} 秒前") + f" · 缺失或无效目标：{snapshot['missing_targets']}",
             "增长值沿用各任务原始单位，不跨任务相加；预计时间仅基于近期实测斜率，不保证奖励到账。",
             "持续无增长超过 max(5分钟, 3个查询间隔) 提醒；刷新失败/过期优先显示数据不可用。",
             "",]
    for i, row in enumerate(snapshot["rows"], 1):
        lines.append(f"{i}. {row['name']}：{row['current']:g}/{row['target']:g} · 本观察段 +{row['gain']:g}")
        lines.append(f"   {STATE_LABELS[row['state']]}" + (
            f" · 约 {max(1, math.ceil(row['eta_seconds'] / 60))} 分钟达标" if row['eta_seconds'] is not None else ""))
        if row["resets"]:
            lines.append(f"   检测到进度回退或目标变更 {row['resets']} 次，已重建基线")
    return "\n".join(lines)
