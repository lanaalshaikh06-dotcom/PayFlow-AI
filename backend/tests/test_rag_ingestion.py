from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SPEC_PATH = REPO_ROOT / "docs" / "business_specification.md"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rag import (  # noqa: E402
    ingest_markdown_file,
    load_markdown_document,
    partition_chunks_by_category,
)


class TestRagIngestion(unittest.TestCase):
    def test_markdown_loading_and_section_hierarchy(self) -> None:
        doc = load_markdown_document(SPEC_PATH, repo_root=REPO_ROOT)
        self.assertEqual(doc.source_filename, "business_specification.md")
        self.assertEqual(doc.source_path, "docs/business_specification.md")
        self.assertIn("PayFlow AI", doc.doc_title)
        self.assertGreater(len(doc.sections), 25)

        by_num_title = {(s.section_number, s.section_title): s for s in doc.sections}
        self.assertIn(("3.1", "Wallet Balance and Transaction Limits"), by_num_title)
        s31 = by_num_title[("3.1", "Wallet Balance and Transaction Limits")]
        self.assertEqual(s31.heading_level, 2)
        self.assertEqual(
            s31.heading_path,
            (
                "3. Financial Services and Business Rules",
                "3.1 Wallet Balance and Transaction Limits",
            ),
        )
        self.assertEqual(s31.knowledge_category, "business_policy")
        self.assertTrue(s31.has_table)

        # Unnumbered subheading inherits parent section number (6.2)
        self.assertIn(("6.2", "Priority 1 – Critical"), by_num_title)
        p1 = by_num_title[("6.2", "Priority 1 – Critical")]
        self.assertEqual(p1.heading_level, 3)
        self.assertEqual(p1.knowledge_category, "business_policy")

    def test_separates_business_policy_from_internal_implementation(self) -> None:
        chunks = ingest_markdown_file(SPEC_PATH, repo_root=REPO_ROOT)
        partitioned = partition_chunks_by_category(chunks)

        policy_chunks = partitioned["business_policy"]
        internal_chunks = partitioned["internal_implementation"]

        self.assertGreater(len(policy_chunks), 0)
        self.assertGreater(len(internal_chunks), 0)
        self.assertEqual(len(policy_chunks) + len(internal_chunks), len(chunks))

        policy_top_nums = {
            c.metadata["section_number"].split(".", 1)[0] for c in policy_chunks
        }
        internal_top_nums = {
            c.metadata["section_number"].split(".", 1)[0] for c in internal_chunks
        }
        self.assertTrue(policy_top_nums.issubset({"1", "2", "3", "4", "5", "6", "7"}))
        self.assertTrue(internal_top_nums.isdisjoint({"1", "2", "3", "4", "5", "6", "7"}))

    def test_financial_tables_are_preserved_intact(self) -> None:
        # Even with a tighter max_chars, Markdown tables must never be split mid-table
        chunks = ingest_markdown_file(SPEC_PATH, repo_root=REPO_ROOT, max_chars=450)
        limits_chunks = [
            c for c in chunks if c.metadata["section_number"] == "3.1"
        ]
        self.assertTrue(any(c.metadata["contains_table"] for c in limits_chunks))
        table_chunk = next(c for c in limits_chunks if c.metadata["contains_table"])
        self.assertIn("Maximum wallet balance", table_chunk.raw_text)
        self.assertIn("$2,000", table_chunk.raw_text)
        self.assertIn("Maximum daily wallet top-ups", table_chunk.raw_text)
        self.assertIn("$1,500", table_chunk.raw_text)

        fees_chunks = [
            c for c in chunks if c.metadata["section_number"] == "3.2"
        ]
        fee_table_chunk = next(c for c in fees_chunks if c.metadata["contains_table"])
        self.assertIn("Internal wallet transfer", fee_table_chunk.raw_text)
        self.assertIn("$0.50", fee_table_chunk.raw_text)
        self.assertIn("Refund processing", fee_table_chunk.raw_text)

    def test_chunk_boundaries_preserve_section_context_and_rules(self) -> None:
        chunks = ingest_markdown_file(SPEC_PATH, repo_root=REPO_ROOT, max_chars=500)
        for chunk in chunks:
            self.assertLessEqual(len(chunk.metadata["heading_path"]), 6)
            self.assertIn(chunk.metadata["section_title"], chunk.text)
            if chunk.metadata["section_number"] != "0":
                self.assertIn(f"Section {chunk.metadata['section_number']}", chunk.text)
            # No chunk body should start or end with a broken table separator alone
            self.assertFalse(chunk.raw_text.strip().startswith("| ---"))

    def test_metadata_completeness_and_stable_chunk_ids(self) -> None:
        first_run = ingest_markdown_file(SPEC_PATH, repo_root=REPO_ROOT)
        second_run = ingest_markdown_file(SPEC_PATH, repo_root=REPO_ROOT)

        first_ids = [c.chunk_id for c in first_run]
        second_ids = [c.chunk_id for c in second_run]
        self.assertEqual(first_ids, second_ids)
        self.assertEqual(len(first_ids), len(set(first_ids)))

        required_keys = {
            "chunk_id",
            "source_filename",
            "source_path",
            "doc_title",
            "knowledge_category",
            "section_number",
            "section_title",
            "heading_level",
            "heading_path",
            "language",
            "chunk_index",
            "total_chunks_in_section",
            "contains_table",
            "char_count",
        }
        for chunk in first_run:
            self.assertTrue(required_keys.issubset(chunk.metadata.keys()))
            self.assertEqual(chunk.metadata["chunk_id"], chunk.chunk_id)
            self.assertEqual(chunk.metadata["source_filename"], "business_specification.md")
            self.assertIn(chunk.metadata["language"], {"en", "ar", "mixed"})

    def test_arabic_and_bilingual_content_preservation(self) -> None:
        chunks = ingest_markdown_file(SPEC_PATH, repo_root=REPO_ROOT)
        s15_5 = [c for c in chunks if c.metadata["section_number"] == "15.5"]
        self.assertGreater(len(s15_5), 0)
        combined_s15_5 = "\n".join(c.raw_text for c in s15_5)
        self.assertIn("تم خصم المبلغ ولكن المستلم لم يحصل عليه.", combined_s15_5)
        self.assertTrue(any(c.metadata["language"] == "mixed" for c in s15_5))

        # Pure Arabic policy document fixture
        arabic_md = (
            "# 3. سياسة الرسوم والحدود\n\n"
            "## 3.1 حدود المحفظة\n\n"
            "| القاعدة | الحد |\n"
            "| --- | --- |\n"
            "| الحد الأقصى للرصيد | 2,000 دولار |\n"
            "| رسوم التحويل الداخلي | 0.50 دولار |\n\n"
            "- لا تُفرض رسوم على التحويلات الفاشلة.\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            ar_file = Path(tmpdir) / "arabic_policy.md"
            ar_file.write_text(arabic_md, encoding="utf-8")
            ar_chunks = ingest_markdown_file(ar_file)
            self.assertEqual(len(ar_chunks), 1)
            c = ar_chunks[0]
            self.assertEqual(c.metadata["language"], "ar")
            self.assertEqual(c.metadata["knowledge_category"], "business_policy")
            self.assertEqual(c.metadata["section_number"], "3.1")
            self.assertTrue(c.metadata["contains_table"])
            self.assertIn("2,000 دولار", c.raw_text)
            self.assertIn("لا تُفرض رسوم على التحويلات الفاشلة.", c.raw_text)

    def test_arabic_policy_ids_and_metadata_do_not_trigger_mixed_language(self) -> None:
        arabic_with_ids = (
            "# PayFlow Wallet – قاعدة المعرفة للسياسات (العربية)\n\n"
            "# 2. [POL-FEES v1.0] سياسة الرسوم والحدود\n\n"
            "## 2.2 [POL-FEES-2] رسوم المعاملات\n\n"
            "التحويل الداخلي بين المحافظ: 0.50 دولار. شحن المحفظة والدفع للتجار مجانية.\n\n"
            "## 2.3 [POL-FEES-3] أسعار الاشتراكات\n\n"
            "تحدد الجهة التاجرة الخارجية أسعار الاشتراكات، وليس PayFlow Wallet.\n\n"
            "## 7.1 [POL-SECURITY-1] قواعد حماية البيانات\n\n"
            "لا يجوز طلب كلمات المرور أو CVV أو أرقام البطاقات عبر المحادثة.\n\n"
            "## 8.1 [POL-TABLE-1] جدول الحدود\n\n"
            "| القاعدة | الحد |\n"
            "| --- | --- |\n"
            "| POL-LIMIT-1 | 500 دولار |\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            ar_file = Path(tmpdir) / "policies_ar.md"
            ar_file.write_text(arabic_with_ids, encoding="utf-8")
            chunks = ingest_markdown_file(ar_file)
            self.assertEqual(len(chunks), 4)
            for chunk in chunks:
                self.assertEqual(
                    chunk.metadata["language"],
                    "ar",
                    f"Expected 'ar' for {chunk.metadata['section_title']}, got {chunk.metadata['language']}",
                )
