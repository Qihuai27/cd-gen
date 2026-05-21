import unittest

from longci_bench.schemas import ToolRequest, ToolResponse
from longci_bench.tools import (
    CallableTool,
    ImageryMapTool,
    StyleCandidateRewriteTool,
    StyleContradictionScanTool,
    StyleFitTool,
    StyleRewriteTool,
    StyleVectorizeTool,
    SyntaxMapTool,
    build_default_registry,
)


class StyleToolTests(unittest.TestCase):
    def test_registry_exposes_style_tool_group(self):
        registry = build_default_registry()
        contract = registry.contract()

        self.assertIn("style_tool", contract["tool_groups"])
        self.assertEqual(
            set(contract["tool_groups"]["style_tool"]["tools"]),
            {
                "style_vectorize",
                "style_fit",
                "style_candidate_rewrite",
                "style_rewrite",
                "imagery_map",
                "syntax_map",
                "style_contradiction_scan",
            },
        )

    def test_style_vectorize_returns_nearest_style(self):
        response = StyleVectorizeTool().run(
            ToolRequest("style_vectorize", "淡月涵江，短笛在远。", metadata={"input_mode": "text"})
        )

        self.assertTrue(response.passed)
        self.assertEqual(response.metadata["operation"], "style_vectorize")
        self.assertEqual(response.metadata["nearest_styles"][0]["style_id"], "jiang_kui_qingkong")
        self.assertIn("imagery_cold_light", response.metadata["style_vector"]["dimensions"])
        self.assertGreater(response.metrics["top_similarity"], 0)

    def test_style_rewrite_respects_slot_and_char_count(self):
        response = StyleRewriteTool().run(
            ToolRequest(
                "style_rewrite",
                "月光照着江上的船",
                cipai="疏影",
                metadata={
                    "slot": "line_2_phrase",
                    "target_style": "jiang_kui_qingkong",
                    "prosody_constraints": {"char_count": 4, "ban_units": ["照着"]},
                },
            )
        )

        self.assertTrue(response.passed)
        self.assertGreaterEqual(response.metrics["candidate_count"], 1)
        top = response.metadata["candidates"][0]
        self.assertEqual(top["slot"], "line_2_phrase")
        self.assertEqual(len(top["text"]), 4)
        self.assertIn(top["text"], {"淡月涵江", "江月微明", "冷月横江", "淡月归舟", "江月孤舟"})

    def test_imagery_map_returns_style_compatible_imagery(self):
        response = ImageryMapTool().run(
            ToolRequest(
                "imagery_map",
                "月光",
                metadata={"target_style": "jiang_kui_qingkong", "semantic_role": "cold_light"},
            )
        )

        self.assertTrue(response.passed)
        targets = {item["target_imagery"] for item in response.metadata["results"]}
        self.assertIn("淡月", targets)
        self.assertEqual(response.metadata["results"][0]["semantic_role"], "cold_light")

    def test_syntax_map_returns_style_syntax_candidates(self):
        response = SyntaxMapTool().run(
            ToolRequest("syntax_map", "月光照着江上的船", metadata={"target_style": "jiang_kui_qingkong"})
        )

        self.assertTrue(response.passed)
        top = response.metadata["results"][0]
        self.assertIn("rewritten_syntax", top)
        self.assertIn("moonlight", top["kept_semantics"])
        self.assertGreater(top["style_score"], 0)

    def test_style_contradiction_scan_reports_spans(self):
        response = StyleContradictionScanTool().run(
            ToolRequest(
                "style_contradiction_scan",
                "开心漂亮的月光照着江上的船。",
                metadata={"target_style": "jiang_kui_qingkong"},
            )
        )

        self.assertFalse(response.passed)
        self.assertGreaterEqual(response.metrics["contradiction_count"], 2)
        issue_types = {item["type"] for item in response.issues}
        self.assertIn("style_contradiction", issue_types)
        contradiction_types = {item["type"] for item in response.metadata["contradictions"]}
        self.assertIn("register", contradiction_types)
        self.assertIsNotNone(response.issues[0]["span"]["line"])

    def test_style_fit_rejects_external_constraints(self):
        response = StyleFitTool().run(
            ToolRequest(
                "style_fit",
                "开心漂亮的月光。",
                metadata={"target_style": "jiang_kui_qingkong", "style_vector": {"x": 1}},
            )
        )

        self.assertFalse(response.passed)
        self.assertEqual(response.issues[0]["type"], "illegal_external_constraint")
        self.assertEqual(response.issues[0]["illegal_keys"], ["style_vector"])

    def test_style_fit_can_use_rule_derived_target_sentence_context(self):
        captured = []

        def backend(payload):
            captured.append(dict(payload))
            return {
                "style_score": 0.3,
                "contradictions": [
                    {
                        "type": "register",
                        "span": {"start": 0, "end": 2, "text": "开心"},
                        "severity": "high",
                    }
                ],
            }

        tool = StyleFitTool(rule_tool=_rule_tool([2, 4]), fitting_backend=backend)
        response = tool.run(
            ToolRequest(
                "style_fit",
                "风月，开心漂亮。",
                cipai="疏影",
                metadata={"target_style": "jiang_kui_qingkong", "target_sentence": "开心漂亮"},
            )
        )

        self.assertFalse(response.passed)
        self.assertEqual(captured[0]["target_sentence"], "开心漂亮")
        self.assertEqual(captured[0]["rule_window"]["sentence_char_count"], 4)
        self.assertEqual(response.metadata["target_sentence"]["sentence_index_1based"], 2)
        self.assertEqual(response.issues[0]["span"]["start"], 3)

    def test_style_fit_full_text_does_not_require_rule_backend(self):
        response = StyleFitTool().run(
            ToolRequest(
                "style_fit",
                "淡月涵江，短笛在远。",
                metadata={"target_style": "jiang_kui_qingkong"},
            )
        )

        self.assertTrue(response.passed)
        self.assertIsNone(response.metadata["target_sentence"])
        self.assertGreater(response.metrics["style_score"], 0.5)

    def test_style_fit_target_sentence_requires_rule_backend(self):
        response = StyleFitTool().run(
            ToolRequest(
                "style_fit",
                "风月，开心漂亮。",
                cipai="疏影",
                metadata={"target_style": "jiang_kui_qingkong", "target_sentence": "开心漂亮"},
            )
        )

        self.assertFalse(response.passed)
        self.assertEqual(response.issues[0]["type"], "rule_backend_required")

    def test_style_candidate_rewrite_rejects_external_constraints(self):
        tool = StyleCandidateRewriteTool(rule_tool=_rule_tool([4]))

        response = tool.run(
            ToolRequest(
                "style_candidate_rewrite",
                "月光照船。",
                cipai="疏影",
                metadata={
                    "target_style": "jiang_kui_qingkong",
                    "target_sentence": "月光照船",
                    "prosody_constraints": {"char_count": 4},
                },
            )
        )

        self.assertFalse(response.passed)
        self.assertEqual(response.issues[0]["type"], "illegal_external_constraint")

    def test_style_candidate_rewrite_backend_receives_internal_rule_window(self):
        captured = []

        def backend(payload):
            captured.append(dict(payload))
            return {"candidates": [{"sentence": "淡月归舟", "risk": "low"}]}

        tool = StyleCandidateRewriteTool(
            rule_tool=_rule_tool([4]),
            judou_tool=_pass_tool("check_judou"),
            prosody_tool=_pass_tool("check_prosody"),
            rhyme_repeat_tool=_pass_tool("check_rhyme_repeat"),
            fitting_backend=backend,
        )
        response = tool.run(
            ToolRequest(
                "style_candidate_rewrite",
                "月光照船。",
                cipai="疏影",
                metadata={"target_style": "jiang_kui_qingkong", "target_sentence": "月光照船"},
            )
        )

        self.assertTrue(response.passed)
        self.assertEqual(captured[0]["target_sentence"], "月光照船")
        self.assertEqual(captured[0]["rule_window"]["sentence_char_count"], 4)
        self.assertEqual(captured[0]["style_profile"]["style_id"], "jiang_kui_qingkong")
        self.assertEqual(response.metadata["best_candidate"]["sentence"], "淡月归舟")
        self.assertEqual(response.metadata["best_candidate"]["patched_text"], "淡月归舟。")

    def test_style_candidate_rewrite_requires_unique_target_sentence(self):
        tool = StyleCandidateRewriteTool(rule_tool=_rule_tool([4, 4]))

        missing = tool.run(
            ToolRequest(
                "style_candidate_rewrite",
                "月光照船，淡月归舟。",
                cipai="疏影",
                metadata={"target_style": "jiang_kui_qingkong", "target_sentence": "江月孤舟"},
            )
        )
        ambiguous = tool.run(
            ToolRequest(
                "style_candidate_rewrite",
                "月光照船，月光照船。",
                cipai="疏影",
                metadata={"target_style": "jiang_kui_qingkong", "target_sentence": "月光照船"},
            )
        )

        self.assertFalse(missing.passed)
        self.assertEqual(missing.issues[0]["type"], "target_sentence_not_found")
        self.assertFalse(ambiguous.passed)
        self.assertEqual(ambiguous.issues[0]["type"], "ambiguous_target_sentence")

    def test_style_candidate_rewrite_filters_wrong_char_count(self):
        def backend(payload):
            return {"candidates": [{"sentence": "淡月", "risk": "low"}]}

        tool = StyleCandidateRewriteTool(
            rule_tool=_rule_tool([4]),
            judou_tool=_pass_tool("check_judou"),
            prosody_tool=_pass_tool("check_prosody"),
            rhyme_repeat_tool=_pass_tool("check_rhyme_repeat"),
            fitting_backend=backend,
        )

        response = tool.run(
            ToolRequest(
                "style_candidate_rewrite",
                "月光照船。",
                cipai="疏影",
                metadata={"target_style": "jiang_kui_qingkong", "target_sentence": "月光照船"},
            )
        )

        self.assertFalse(response.passed)
        validation = response.metadata["rejected_candidates"][0]["validation"]
        self.assertFalse(validation["sentence_char_count_passed"])
        self.assertEqual(validation["expected_sentence_char_count"], 4)
        self.assertEqual(validation["actual_sentence_char_count"], 2)

    def test_style_candidate_rewrite_filters_high_style_contradiction(self):
        def backend(payload):
            return {"candidates": [{"sentence": "开心漂亮", "risk": "high"}]}

        tool = StyleCandidateRewriteTool(
            rule_tool=_rule_tool([4]),
            judou_tool=_pass_tool("check_judou"),
            prosody_tool=_pass_tool("check_prosody"),
            rhyme_repeat_tool=_pass_tool("check_rhyme_repeat"),
            fitting_backend=backend,
        )

        response = tool.run(
            ToolRequest(
                "style_candidate_rewrite",
                "月光照船。",
                cipai="疏影",
                metadata={"target_style": "jiang_kui_qingkong", "target_sentence": "月光照船"},
            )
        )

        self.assertFalse(response.passed)
        validation = response.metadata["rejected_candidates"][0]["validation"]
        self.assertFalse(validation["style_passed"])
        self.assertGreater(validation["style_contradiction_count"], 0)

    def test_style_candidate_rewrite_validates_patched_full_text(self):
        seen = []

        def backend(payload):
            return {"candidates": [{"sentence": "淡月归舟", "risk": "low"}]}

        def prosody_handler(request):
            seen.append(request.text)
            return ToolResponse(request.tool_name, passed=False)

        tool = StyleCandidateRewriteTool(
            rule_tool=_rule_tool([4]),
            judou_tool=_pass_tool("check_judou"),
            prosody_tool=CallableTool("check_prosody", prosody_handler),
            rhyme_repeat_tool=_pass_tool("check_rhyme_repeat"),
            fitting_backend=backend,
        )
        response = tool.run(
            ToolRequest(
                "style_candidate_rewrite",
                "月光照船。",
                cipai="疏影",
                metadata={"target_style": "jiang_kui_qingkong", "target_sentence": "月光照船"},
            )
        )

        self.assertFalse(response.passed)
        self.assertEqual(seen, ["淡月归舟。"])
        self.assertEqual(response.issues[0]["type"], "candidate_validation_failed")
        self.assertEqual(response.metadata["rejected_candidates"][0]["validation"]["check_prosody"], False)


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


if __name__ == "__main__":
    unittest.main()
