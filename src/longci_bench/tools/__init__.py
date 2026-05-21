"""Tool implementations and registry."""

from .imagery import ImageryRecallTool
from .prosody import ProsodyTool
from .registry import ToolRegistry, build_default_registry
from .repetition import RepetitionTool
from .repeat_repair import (
    REPEAT_REPAIR_TOOL_NAME,
    SINGLE_CHAR_REPEAT_REPAIR_TOOL_NAME,
    SUBSTRING_REPEAT_REPAIR_TOOL_NAME,
    RepeatRepairTool,
    SingleCharRepeatRepairTool,
    SubstringRepeatRepairTool,
)
from .style import (
    STYLE_TOOL_NAMES,
    ImageryMapTool,
    StyleCandidateRewriteTool,
    StyleContradictionScanTool,
    StyleDatabase,
    StyleFitTool,
    StyleRewriteTool,
    StyleVectorizeTool,
    SyntaxMapTool,
    build_style_tools,
)
from .external import CallableTool, ExternalHTTPTool
from .examples import EXAMPLE_LOOKUP_TOOL_NAME, RemoteExampleLookupTool
from .configured import ConfiguredTool, apply_toolset_config
from .fangcun import (
    FANGCUN_AUXILIARY_TOOL_NAMES,
    FANGCUN_BASE_TOOL_NAMES,
    FangcunAllusionSearchTool,
    FangcunBaseProsodyTool,
    FangcunCharLookupTool,
    FangcunDataClient,
    FangcunJudouTool,
    FangcunPhraseSuggestTool,
    FangcunProsodyTool,
    FangcunRhymeRepeatTool,
    FangcunRhymeListTool,
    FangcunRhymeLookupTool,
    FangcunRuleGuideTool,
    FangcunRuleLookupTool,
    LOCAL_POETICS_BASE_TOOL_NAMES,
    LOCAL_POETICS_EXTRA_TOOL_NAMES,
    LOCAL_POETICS_LEXICAL_TOOL_NAMES,
)

PoeticsAllusionSearchTool = FangcunAllusionSearchTool
PoeticsBaseProsodyTool = FangcunBaseProsodyTool
PoeticsCharLookupTool = FangcunCharLookupTool
PoeticsDataClient = FangcunDataClient
PoeticsJudouTool = FangcunJudouTool
PoeticsPhraseSuggestTool = FangcunPhraseSuggestTool
PoeticsProsodyTool = FangcunProsodyTool
PoeticsRhymeRepeatTool = FangcunRhymeRepeatTool
PoeticsRhymeListTool = FangcunRhymeListTool
PoeticsRhymeLookupTool = FangcunRhymeLookupTool
PoeticsRuleGuideTool = FangcunRuleGuideTool
PoeticsRuleLookupTool = FangcunRuleLookupTool

__all__ = [
    "ImageryRecallTool",
    "CallableTool",
    "ConfiguredTool",
    "EXAMPLE_LOOKUP_TOOL_NAME",
    "ExternalHTTPTool",
    "FANGCUN_AUXILIARY_TOOL_NAMES",
    "FANGCUN_BASE_TOOL_NAMES",
    "LOCAL_POETICS_BASE_TOOL_NAMES",
    "LOCAL_POETICS_EXTRA_TOOL_NAMES",
    "LOCAL_POETICS_LEXICAL_TOOL_NAMES",
    "FangcunAllusionSearchTool",
    "FangcunBaseProsodyTool",
    "FangcunCharLookupTool",
    "FangcunDataClient",
    "FangcunJudouTool",
    "FangcunPhraseSuggestTool",
    "FangcunProsodyTool",
    "FangcunRhymeRepeatTool",
    "FangcunRhymeListTool",
    "FangcunRhymeLookupTool",
    "FangcunRuleGuideTool",
    "FangcunRuleLookupTool",
    "PoeticsAllusionSearchTool",
    "PoeticsBaseProsodyTool",
    "PoeticsCharLookupTool",
    "PoeticsDataClient",
    "PoeticsJudouTool",
    "PoeticsPhraseSuggestTool",
    "PoeticsProsodyTool",
    "PoeticsRhymeRepeatTool",
    "PoeticsRhymeListTool",
    "PoeticsRhymeLookupTool",
    "PoeticsRuleGuideTool",
    "PoeticsRuleLookupTool",
    "RemoteExampleLookupTool",
    "ProsodyTool",
    "REPEAT_REPAIR_TOOL_NAME",
    "SINGLE_CHAR_REPEAT_REPAIR_TOOL_NAME",
    "SUBSTRING_REPEAT_REPAIR_TOOL_NAME",
    "RepeatRepairTool",
    "SingleCharRepeatRepairTool",
    "SubstringRepeatRepairTool",
    "RepetitionTool",
    "STYLE_TOOL_NAMES",
    "ImageryMapTool",
    "StyleCandidateRewriteTool",
    "StyleContradictionScanTool",
    "StyleDatabase",
    "StyleFitTool",
    "StyleRewriteTool",
    "StyleVectorizeTool",
    "SyntaxMapTool",
    "ToolRegistry",
    "apply_toolset_config",
    "build_default_registry",
    "build_style_tools",
]
