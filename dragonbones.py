"""
DragonBones JSON 解析器
支持 DragonBones 5.x 导出格式
"""

import json
import math
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Transform:
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0
    scaleX: float = 1.0
    scaleY: float = 1.0

    @staticmethod
    def from_dict(d: dict) -> "Transform":
        return Transform(
            x        = d.get("x", 0.0),
            y        = d.get("y", 0.0),
            rotation = d.get("rotate", d.get("rotation", d.get("skX", 0.0))),
            scaleX   = d.get("scaleX", 1.0),
            scaleY   = d.get("scaleY", 1.0),
        )


@dataclass
class Bone:
    name: str
    parent: Optional[str]
    transform: Transform
    length: float = 0.0


@dataclass
class Slot:
    name: str
    bone: str
    display_index: int = 0
    color_alpha: float = 1.0


@dataclass
class DisplayFrame:
    frame: int
    value: int


@dataclass
class BoneFrame:
    frame: int
    transform: Transform
    tween_easing: Optional[float] = None


@dataclass
class AnimationClip:
    name: str
    duration: int
    play_times: int
    bone_timelines: dict
    slot_timelines: dict


@dataclass
class Armature:
    name: str
    frame_rate: int
    bones: list
    slots: list
    skins: dict
    animations: dict


def _parse_bones(raw_bones: list) -> list:
    bones = []
    for b in raw_bones:
        bones.append(Bone(
            name      = b["name"],
            parent    = b.get("parent"),
            transform = Transform.from_dict(b.get("transform", {})),
            length    = b.get("length", 0.0),
        ))
    return bones


def _parse_slots(raw_slots: list) -> list:
    slots = []
    for s in raw_slots:
        slots.append(Slot(
            name          = s["name"],
            bone          = s["parent"],
            display_index = s.get("displayIndex", 0),
        ))
    return slots


def _parse_skins(raw_skins: list) -> dict:
    skins = {}
    for skin in raw_skins:
        # DragonBones 5.x 默认皮肤名为空字符串，统一映射为 "default"
        skin_name = skin.get("name", "") or "default"
        slot_map = {}
        slot_transform_map = {}
        for slot in skin.get("slot", []):
            displays = []
            transforms = []
            for d in slot.get("display", []):
                # 优先用 path 字段，其次用 name 字段
                img_name = d.get("path") or d.get("name", "")
                displays.append(img_name)
                # 解析 display 绑定偏移（图片中心相对于骨骼原点的偏移）
                transforms.append(Transform.from_dict(d.get("transform", {})))
            slot_map[slot["name"]] = displays
            slot_transform_map[slot["name"]] = transforms
        skins[skin_name] = slot_map
        skins[skin_name + "__transforms"] = slot_transform_map
    return skins


def _parse_bone_timeline(timeline: dict) -> list:
    frames = []
    t = 0
    for f in timeline.get("frame", []):
        frames.append(BoneFrame(
            frame        = t,
            transform    = Transform.from_dict(f.get("transform", {})),
            tween_easing = f.get("tweenEasing"),
        ))
        t += f.get("duration", 1)
    return frames


def _parse_slot_timeline(timeline: dict) -> list:
    frames = []
    t = 0
    for f in timeline.get("frame", []):
        frames.append(DisplayFrame(
            frame = t,
            value = f.get("value", f.get("displayIndex", 0)),
        ))
        t += f.get("duration", 1)
    return frames


def _parse_animations(raw_anims: list) -> dict:
    animations = {}
    for a in raw_anims:
        bone_tl = {}
        for tl in a.get("bone", []):
            bone_tl[tl["name"]] = _parse_bone_timeline(tl)

        slot_tl = {}
        for tl in a.get("slot", []):
            slot_tl[tl["name"]] = _parse_slot_timeline(tl)

        animations[a["name"]] = AnimationClip(
            name           = a["name"],
            duration       = a.get("duration", 1),
            play_times     = a.get("playTimes", 0),
            bone_timelines = bone_tl,
            slot_timelines = slot_tl,
        )
    return animations


def load(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    result = {}
    for raw in data.get("armature", []):
        name = raw["name"]
        result[name] = Armature(
            name       = name,
            frame_rate = raw.get("frameRate", data.get("frameRate", 24)),
            bones      = _parse_bones(raw.get("bone", [])),
            slots      = _parse_slots(raw.get("slot", [])),
            skins      = _parse_skins(raw.get("skin", [])),
            animations = _parse_animations(raw.get("animation", [])),
        )
    return result


def lerp_transform(a: Transform, b: Transform, t: float) -> Transform:
    def lerp(x, y): return x + (y - x) * t
    return Transform(
        x        = lerp(a.x,        b.x),
        y        = lerp(a.y,        b.y),
        rotation = lerp(a.rotation, b.rotation),
        scaleX   = lerp(a.scaleX,   b.scaleX),
        scaleY   = lerp(a.scaleY,   b.scaleY),
    )


def get_bone_transform_at(clip: AnimationClip, bone_name: str,
                          frame: float) -> Transform:
    timeline = clip.bone_timelines.get(bone_name, [])
    if not timeline:
        return Transform()

    prev = timeline[0]
    for kf in timeline:
        if kf.frame <= frame:
            prev = kf
        else:
            break

    next_frames = [kf for kf in timeline if kf.frame > frame]
    if not next_frames or prev.tween_easing is None:
        return prev.transform

    nxt = next_frames[0]
    t = (frame - prev.frame) / max(nxt.frame - prev.frame, 1)
    return lerp_transform(prev.transform, nxt.transform, t)