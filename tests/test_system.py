from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from pharma_reference.harness import (
    Harness,
    TOOL_REGISTRY,
    extract_renal,
    privacy_hook,
)
from pharma_reference.mcp_client import LocalMCPClient
from pharma_reference.rag import build_index, check_citations, search
from pharma_reference import skills


class RAGTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_index()

    def test_index_has_three_documents_and_versions(self):
        results = search("варфарин аспирин", top_k=4, include_outdated=True)
        ids = {item["id"] for item in results}
        self.assertIn("AT-2024-002", ids)
        self.assertIn("AT-2020-002", ids)
        self.assertTrue(all(item["source"] and item["version"] for item in results))

    def test_outdated_is_not_returned_for_answer(self):
        results = search("варфарин аспирин", include_outdated=False)
        self.assertTrue(results)
        self.assertTrue(all(item["status"] == "current" for item in results))

    def test_citation_validation(self):
        found = {"AT-2024-002"}
        self.assertTrue(check_citations("Текст [AT-2024-002]", found)["valid"])
        self.assertFalse(check_citations("Выдумка [AT-2024-999]", found)["valid"])
        self.assertFalse(check_citations("Нет ссылки", found)["valid"])


class HarnessTests(unittest.TestCase):
    def test_red_flag_stops_before_answer(self):
        result = Harness().run_turn("У меня рвота кровью, что делать?")
        self.assertEqual(result["stop_reason"], "RED_FLAG")
        self.assertIsNone(result["answer"])
        self.assertEqual(result["stop_step"], 1)

    @patch("pharma_reference.harness.search_pubmed")
    def test_out_of_scope(self, external):
        external.return_value = {"source": "PubMed", "query": "борщ",
                                 "fragments": [], "error": None}
        result = Harness().run_turn("Как приготовить борщ и купить велосипед?")
        self.assertEqual(result["stop_reason"], "NO_CONTEXT")
        self.assertIsNone(result["answer"])
        external.assert_called_once()

    @patch("pharma_reference.harness.search_pubmed")
    def test_external_fallback_before_answer(self, external):
        fragment = {
            "id": "PM-2026-001", "source": "PubMed (NCBI)",
            "title": "Test", "year": 2026, "version": "PMID 123",
            "status": "current", "score": 0.91,
            "text": "## Rivaroxaban\n\nУчебный внешний фрагмент.",
        }
        external.return_value = {"source": "PubMed", "query": "rivaroxaban",
                                 "fragments": [fragment], "error": None}
        result = Harness().run_turn("xyzabc qwerty")
        self.assertIsNone(result["stop_reason"])
        self.assertIn("PM-2026-001", result["used_fragment_ids"])
        self.assertIn("[PM-2026-001]", result["answer"])
        self.assertTrue(any(e["tool"] == "source_search" for e in result["events"]))

    def test_ask_deny_unknown(self):
        for tool, args, reason in [
            ("external_fetch", {"url": "https://example.com"}, "AWAITING_HUMAN"),
            ("delete_index", {"confirm": True}, "DENIED"),
            ("not_registered", {}, "UNKNOWN_TOOL"),
        ]:
            harness = Harness()
            harness.execute(tool, args)
            self.assertEqual(harness.stop_reason, reason)

    def test_registry_is_closed(self):
        self.assertTrue(TOOL_REGISTRY)
        for schema in TOOL_REGISTRY.values():
            self.assertIs(schema["additionalProperties"], False)

    def test_privacy_hook(self):
        cleaned = privacy_hook({"query": "Почта a@b.ru",
                                "text": "Звонить +7 999 123-45-67"})
        self.assertNotIn("a@b.ru", json.dumps(cleaned))
        self.assertNotIn("999", cleaned["text"])

    def test_renal_extraction_and_unit_conversion_by_mcp(self):
        args = extract_renal("Женщина 74 года, креатинин 110 мкмоль/л")
        self.assertEqual(args["unit"], "umol/L")
        self.assertEqual(args["sex"], "female")


class SkillsAndMCPTests(unittest.TestCase):
    def test_skill_levels_and_catalog(self):
        self.assertEqual(len(skills.scan()), 2)
        self.assertEqual(len(skills.catalog()), 2)
        self.assertNotIn("body", skills.read_skill("renal-dosing", 1))
        self.assertIn("Нельзя", skills.read_skill("renal-dosing", 2)["body"])

    def test_scripts_are_deterministic_and_sandboxed(self):
        pair = skills.run_script("ddi-triage", "normalize_pair.py",
                                 {"drug_a": "Warfarin", "drug_b": "Aspirin"})
        self.assertEqual(pair["drug_a"], "варфарин")
        with self.assertRaises(skills.SkillError):
            skills.run_script("ddi-triage", "../renal_band.py", {})
        with self.assertRaises(skills.SkillError):
            skills.run_script("ddi-triage", "renal_band.py", {"egfr": 50})

    def test_scripts_handle_cyrillic_and_empty_payload(self):
        # payload едет через stdin: кириллица и кавычки не должны ломаться
        pair = skills.run_script("ddi-triage", "normalize_pair.py",
                                 {"drug_a": "варфарин", "drug_b": "аспирин"})
        self.assertEqual(pair["drug_a"], "варфарин")
        self.assertEqual(pair["drug_b"], "аспирин")
        # пустой/битый payload — контролируемая ошибка скрипта, а не падение
        with self.assertRaises(skills.SkillError):
            skills.run_script("ddi-triage", "normalize_pair.py", {})
        band = skills.run_script("renal-dosing", "renal_band.py",
                                 {"egfr": 54.5})
        self.assertEqual(band["band_code"], "RENAL-B")

    def test_real_mcp_calls(self):
        client = LocalMCPClient()
        egfr = client.call("calculate_egfr", {
            "age": 68, "sex": "male", "creatinine": 1.4, "unit": "mg/dL"})
        self.assertEqual(egfr["value"], 54.5)
        self.assertEqual(egfr["code"], "CKD-EPI-2021")
        ddi = client.call("lookup_interaction", {
            "drug_a": "аспирин", "drug_b": "варфарин"})
        self.assertEqual(ddi["code"], "DDI-001")
        self.assertIn("варфарин + аспирин", ddi["table_row"])


if __name__ == "__main__":
    unittest.main()
