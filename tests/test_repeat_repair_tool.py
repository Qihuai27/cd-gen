import tempfile
import unittest

from longci_bench.schemas import ToolRequest, ToolResponse
from longci_bench.tools import CallableTool, RepeatRepairTool, SingleCharRepeatRepairTool, SubstringRepeatRepairTool, build_default_registry

from tests.test_fangcun_tool import _fake_fangcun_source


class RepeatRepairToolTests(unittest.TestCase):
    def test_locates_repeated_substrings_and_returns_candidates(self):
        tool = RepeatRepairTool()

        response = tool.run(
            ToolRequest(
                "repeat_repair",
                "风月无边，风月又来。",
                metadata={"ngram_size": 2},
            )
        )

        self.assertTrue(response.passed)
        self.assertEqual(response.metrics["repetition_count"], 1)
        self.assertGreater(response.metrics["candidate_count"], 0)
        repetition = response.metadata["repetitions"][0]
        self.assertEqual(repetition["substring"], "风月")
        self.assertEqual(repetition["occurrence_count"], 2)
        self.assertEqual(repetition["occurrences"][0]["sentence_index"], 1)
        self.assertEqual(repetition["occurrences"][1]["sentence_index"], 2)
        self.assertEqual(repetition["occurrences"][0]["semantic_role"], "scene_imagery")

        best = response.metadata["best_candidate"]
        self.assertIsNotNone(best)
        self.assertNotEqual(best["replacement"], "风月")
        self.assertEqual(best["validation"]["repetition_passed"], True)
        self.assertIn("风月无边", best["patched_text"])
        self.assertNotIn("风月又来", best["patched_text"])

    def test_binds_repeat_targets_to_local_rule_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = _fake_fangcun_source(tmp)
            registry = build_default_registry(fangcun_path=str(source))

            response = registry.run(
                ToolRequest(
                    "repeat_repair",
                    "风月，风月。",
                    cipai="卜算子",
                    metadata={"ngram_size": 2},
                )
            )
            contract = registry.contract()

        self.assertIn("repeat_repair", registry.names())
        self.assertIn("repeat_repair", contract["tool_groups"]["repair_tool"]["tools"])
        self.assertEqual(response.metadata["rule"]["sentence_char_counts"], [2, 2])
        target = response.metadata["repair_targets"][0]
        window = target["repair_window"]
        self.assertEqual(window["sentence_index"], 2)
        self.assertEqual(window["sentence_char_range_1based"], [3, 4])
        self.assertEqual(window["char_range_1based"], [3, 4])
        self.assertEqual(window["tone_pattern"], ["P", "Z"])
        self.assertEqual(window["forbidden_units"], ["风月"])

        best = response.metadata["best_candidate"]
        self.assertTrue(best["validation"]["repetition_passed"])
        self.assertTrue(best["validation"]["judou_passed"])

    def test_can_repair_single_character_repetition_for_strict_short_ci(self):
        tool = RepeatRepairTool()

        response = tool.run(
            ToolRequest(
                "repeat_repair",
                "风月，云月。",
                metadata={"forbid_single_char_repetition": True},
            )
        )

        self.assertTrue(response.passed)
        self.assertEqual(response.metadata["input"]["min_ngram_size"], 1)
        self.assertEqual(response.metrics["final_repetition_min_ngram_size"], 1)
        repetition = response.metadata["repetitions"][0]
        self.assertEqual(repetition["substring"], "月")
        self.assertEqual(repetition["ngram_size"], 1)
        self.assertEqual(repetition["occurrence_count"], 2)

        best = response.metadata["best_candidate"]
        self.assertIsNotNone(best)
        self.assertEqual(best["source"], "月")
        self.assertEqual(best["validation"]["final_repetition_min_ngram_size"], 1)
        self.assertTrue(best["validation"]["repetition_passed"])
        self.assertNotIn("云月", best["patched_text"])

    def test_auto_repetition_threshold_uses_single_char_only_for_short_forms(self):
        tool = RepeatRepairTool()

        short_response = tool.run(
            ToolRequest(
                "repeat_repair",
                "风月，云月。",
                metadata={
                    "auto_repetition_by_form_length": True,
                    "single_char_repetition_max_chars": 60,
                    "validation_only": True,
                },
            )
        )
        long_chars = [chr(0x4E00 + index) for index in range(70)]
        long_chars[10] = "月"
        long_chars[50] = "月"
        long_response = tool.run(
            ToolRequest(
                "repeat_repair",
                "".join(long_chars[:61]),
                metadata={
                    "auto_repetition_by_form_length": True,
                    "single_char_repetition_max_chars": 60,
                    "validation_only": True,
                },
            )
        )

        self.assertFalse(short_response.passed)
        self.assertEqual(short_response.metadata["input"]["form_char_count"], 4)
        self.assertEqual(short_response.metadata["input"]["min_ngram_size"], 1)
        self.assertEqual(short_response.metrics["final_repetition_min_ngram_size"], 1)
        self.assertEqual(short_response.metadata["repetitions"][0]["substring"], "月")
        self.assertTrue(long_response.passed)
        self.assertEqual(long_response.metadata["input"]["form_char_count"], 61)
        self.assertEqual(long_response.metadata["input"]["min_ngram_size"], 2)
        self.assertEqual(long_response.metrics["final_repetition_min_ngram_size"], 2)
        self.assertEqual(long_response.metadata["repetitions"], [])

    def test_no_repetition_returns_empty_results(self):
        tool = RepeatRepairTool()

        response = tool.run(ToolRequest("repeat_repair", "烟水无边，云影又来。", metadata={"ngram_size": 2}))

        self.assertTrue(response.passed)
        self.assertEqual(response.issues, [])
        self.assertEqual(response.metadata["repetitions"], [])
        self.assertEqual(response.metadata["candidates"], [])
        self.assertIsNone(response.metadata["best_candidate"])
        self.assertEqual(response.metrics["candidate_count"], 0)

    def test_fitted_repeat_tools_reject_external_constraints(self):
        tool = SubstringRepeatRepairTool(rule_tool=_rule_tool([2, 2]))

        response = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "风月，风月。",
                cipai="卜算子",
                metadata={"target_sentence": "风月", "tone_pattern": "PZ"},
            )
        )

        self.assertFalse(response.passed)
        self.assertEqual(response.issues[0]["type"], "illegal_external_constraint")
        self.assertEqual(response.issues[0]["illegal_keys"], ["tone_pattern"])

    def test_fitted_repeat_tools_require_unique_target_sentence(self):
        tool = SubstringRepeatRepairTool(rule_tool=_rule_tool([2, 2]))

        missing = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "风月，云花。",
                cipai="卜算子",
                metadata={"target_sentence": "雨花"},
            )
        )
        ambiguous = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "风月，风月。",
                cipai="卜算子",
                metadata={"target_sentence": "风月"},
            )
        )

        self.assertFalse(missing.passed)
        self.assertEqual(missing.issues[0]["type"], "target_sentence_not_found")
        self.assertFalse(ambiguous.passed)
        self.assertEqual(ambiguous.issues[0]["type"], "ambiguous_target_sentence")

    def test_single_char_tool_excludes_chars_covered_by_substring_repeats(self):
        tool = SingleCharRepeatRepairTool(rule_tool=_rule_tool([2, 3]))

        response = tool.run(
            ToolRequest(
                "single_char_repeat_repair",
                "风月，风月深。",
                cipai="卜算子",
                metadata={"target_sentence": "风月深"},
            )
        )

        self.assertTrue(response.passed)
        self.assertEqual(response.metrics["repeat_target_count"], 0)
        self.assertEqual(response.metadata["repeat_targets"], [])

    def test_substring_tool_does_not_report_single_char_repetition(self):
        tool = SubstringRepeatRepairTool(rule_tool=_rule_tool([2, 2]))

        response = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "风月，云月。",
                cipai="卜算子",
                metadata={"target_sentence": "云月"},
            )
        )

        self.assertTrue(response.passed)
        self.assertEqual(response.metrics["repeat_target_count"], 0)

    def test_single_char_tool_reports_free_single_char_repetition_only(self):
        tool = SingleCharRepeatRepairTool(rule_tool=_rule_tool([2, 2, 2, 2]))

        response = tool.run(
            ToolRequest(
                "single_char_repeat_repair",
                "风月，风月，云月，雨月。",
                cipai="卜算子",
                metadata={"target_sentence": "雨月"},
            )
        )

        self.assertEqual(response.metrics["repeat_target_count"], 1)
        target = response.metadata["repeat_targets"][0]
        self.assertEqual(target["unit"], "月")
        self.assertEqual(target["repeat_kind"], "single_char")
        self.assertEqual(target["source_sentence_indices_1based"], [3, 4])
        self.assertEqual(target["min_sentence_distance"], 1)

    def test_substring_tool_keeps_longest_repeated_substring(self):
        tool = SubstringRepeatRepairTool(rule_tool=_rule_tool([3, 4]))

        response = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "寒江月，寒江月深。",
                cipai="卜算子",
                metadata={"target_sentence": "寒江月深"},
            )
        )

        units = [target["unit"] for target in response.metadata["repeat_targets"]]
        self.assertEqual(units, ["寒江月"])

    def test_substring_tool_reports_rule_sentence_distance(self):
        tool = SubstringRepeatRepairTool(rule_tool=_rule_tool([2, 2, 2, 3]))

        response = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "风月，云花，雨花，风月深。",
                cipai="卜算子",
                metadata={"target_sentence": "风月深"},
            )
        )

        target = response.metadata["repeat_targets"][0]
        self.assertEqual(target["unit"], "风月")
        self.assertEqual(target["source_sentence_indices_1based"], [1, 4])
        self.assertEqual(target["min_sentence_distance"], 3)

    def test_fitting_backend_receives_internal_rule_window(self):
        captured = []

        def backend(payload):
            captured.append(dict(payload))
            return {"action": "allow", "reason_code": "intentional_refrain", "candidates": []}

        tool = SubstringRepeatRepairTool(rule_tool=_rule_tool([2, 3]), fitting_backend=backend)
        response = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "风月，风月深。",
                cipai="卜算子",
                metadata={"target_sentence": "风月深"},
            )
        )

        self.assertTrue(response.passed)
        self.assertEqual(captured[0]["target_sentence"], "风月深")
        self.assertEqual(captured[0]["rule_window"]["sentence_char_count"], 3)
        self.assertEqual(captured[0]["rule_window"]["tone_pattern"], ["P", "Z", "P"])
        self.assertEqual(captured[0]["repeat_targets"][0]["unit"], "风月")

    def test_fitted_candidate_must_pass_local_validations(self):
        def backend(payload):
            return {"action": "repair", "candidates": [{"sentence": "烟水深", "risk": "low"}]}

        tool = SubstringRepeatRepairTool(
            rule_tool=_rule_tool([2, 3]),
            judou_tool=_pass_tool("check_judou"),
            prosody_tool=_fail_tool("check_prosody"),
            rhyme_repeat_tool=_pass_tool("check_rhyme_repeat"),
            fitting_backend=backend,
        )

        response = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "风月，风月深。",
                cipai="卜算子",
                metadata={"target_sentence": "风月深"},
            )
        )

        self.assertFalse(response.passed)
        self.assertEqual(response.issues[0]["type"], "candidate_validation_failed")
        self.assertEqual(response.metadata["rejected_candidates"][0]["validation"]["check_prosody"], False)

    def test_fitted_candidate_validates_patched_full_text(self):
        seen = []

        def backend(payload):
            return {"action": "repair", "candidates": [{"sentence": "烟水深", "risk": "low"}]}

        def prosody_handler(request):
            seen.append(request.text)
            return ToolResponse(request.tool_name, passed=True)

        tool = SubstringRepeatRepairTool(
            rule_tool=_rule_tool([2, 3]),
            judou_tool=_pass_tool("check_judou"),
            prosody_tool=CallableTool("check_prosody", prosody_handler),
            rhyme_repeat_tool=_pass_tool("check_rhyme_repeat"),
            fitting_backend=backend,
        )

        response = tool.run(
            ToolRequest(
                "substring_repeat_repair",
                "风月，风月深。",
                cipai="卜算子",
                metadata={"target_sentence": "风月深"},
            )
        )

        self.assertTrue(response.passed)
        self.assertEqual(seen, ["风月，烟水深。"])
        self.assertEqual(response.metadata["best_candidate"]["sentence"], "烟水深")
        self.assertEqual(response.metadata["best_candidate"]["patched_text"], "风月，烟水深。")


def _rule_tool(sentence_counts):
    tone_cycle = ["P", "Z"]
    tone_pattern = [tone_cycle[index % 2] for index in range(sum(sentence_counts))]

    def handler(request):
        return ToolResponse(
            "get_rule",
            passed=True,
            metadata={
                "rule": {
                    "char_count": sum(sentence_counts),
                    "sentence_char_counts": list(sentence_counts),
                    "tone_pattern": tone_pattern,
                    "rhyme_positions_1based": [],
                    "caesura_1based": [],
                }
            },
        )

    return CallableTool("get_rule", handler)


def _pass_tool(name):
    return CallableTool(name, lambda request: ToolResponse(request.tool_name, passed=True))


def _fail_tool(name):
    return CallableTool(name, lambda request: ToolResponse(request.tool_name, passed=False, issues=[{"type": "test_fail"}]))


if __name__ == "__main__":
    unittest.main()
