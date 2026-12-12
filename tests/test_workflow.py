"""示例工作流里写的输入，要和两个节点当前的输入定义逐个对上。"""
import ast
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / "workflows" / "video_transcode_api.json"
VIDEO_CACHED_SOURCE = REPO.parent / "comfyui-video-cached" / "nodes.py"


def workflow_inputs(class_type: str) -> list[str]:
    nodes = json.loads(WORKFLOW.read_text(encoding="utf-8")).values()
    return list(next(node["inputs"] for node in nodes if node["class_type"] == class_type))


def test_transcode_node_inputs_match_the_node(package):
    declared = package.nodes.VideoTranscodeH264.INPUT_TYPES()

    assert workflow_inputs("VideoTranscodeH264") == [*declared["required"], *declared["optional"]]


@pytest.mark.skipif(not VIDEO_CACHED_SOURCE.is_file(), reason="旁边没有 comfyui-video-cached 源码")
def test_video_cached_inputs_match_the_local_video_cached():
    """只读 video-cached 源码里的输入名，不导入它（它依赖 torch 和 ComfyUI）。"""
    tree = ast.parse(VIDEO_CACHED_SOURCE.read_text(encoding="utf-8"))
    loader = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "LoadVideoFromURLCached")
    input_types = next(n for n in loader.body if isinstance(n, ast.FunctionDef) and n.name == "INPUT_TYPES")
    returned = next(n for n in ast.walk(input_types) if isinstance(n, ast.Return)).value
    declared = [key.value for group in returned.values for key in group.keys]

    assert workflow_inputs("LoadVideoFromURLCached_ZHO") == declared
