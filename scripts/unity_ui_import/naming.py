"""File names from layer names."""
from __future__ import annotations

import re

# Photoshop's default layer names say nothing about the asset.
DEFAULT_NAME = re.compile(r"(图层|layer|组|group|矩形|rectangle|圆角矩形|rounded rectangle|椭圆|ellipse|形状|shape|"
                          r"多边形|polygon|直线|line|路径|path|image|img|图片|part|canvas)?[\s_-]*\d*", re.IGNORECASE)
COPY_SUFFIX = re.compile(r"(\s*(拷贝|副本|copy)(\s*\d+)?|\s*\(\d+\))+$", re.IGNORECASE)
INVALID_FILE_CHARS = re.compile(r"[\\/:*?\"<>|\s]+")


def meaningless_name(name: str) -> bool:
    return DEFAULT_NAME.fullmatch(COPY_SUFFIX.sub("", name.strip())) is not None


def file_name(name: str) -> str:
    return INVALID_FILE_CHARS.sub("_", COPY_SUFFIX.sub("", name.strip())).strip("._")[:60]
