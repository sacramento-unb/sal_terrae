"""Unit tests for Structural Query Router (full chapters, scoped docs, exact paragraphs)."""
import unittest

from app.retrieval import (
    HybridRetriever,
    VectorIndexRepository,
    detect_target_documents,
    extract_paragraph_numbers,
    is_full_document_intent,
)


class TestStructuralQueryRouter(unittest.TestCase):
    def test_detects_chapters_roman_arabic_ordinals_and_encyclicals(self):
        self.assertEqual(detect_target_documents("faça um resumo do capítulo 4"), ["notas-tematicas/05-principios-sociais.md"])
        self.assertEqual(detect_target_documents("resuma o capítulo IV"), ["notas-tematicas/05-principios-sociais.md"])
        self.assertEqual(detect_target_documents("síntese do quarto capítulo"), ["notas-tematicas/05-principios-sociais.md"])
        self.assertEqual(
            detect_target_documents("compare os capítulos 3 e 4"),
            ["notas-tematicas/04-pessoa-e-direitos.md", "notas-tematicas/05-principios-sociais.md"],
        )
        self.assertEqual(detect_target_documents("resumo da conclusão"), ["notas-tematicas/14-conclusao.md"])
        self.assertEqual(
            detect_target_documents("o que ensina a Rerum Novarum sobre salário?"),
            ["notas-tematicas/fontes-oficiais/rerum-novarum.md"],
        )

    def test_full_chapter_summary_loads_100_percent_of_chapter_4(self):
        repo = VectorIndexRepository()
        retriever = HybridRetriever(repo)
        pairs, mode = retriever.retrieve("faça um resumo do capítulo 4", top_k=6)

        self.assertIn("integral", mode)
        self.assertIn("05-principios-sociais.md", mode)
        self.assertGreaterEqual(len(pairs), 4)
        self.assertLessEqual(len(pairs), 9)
        self.assertTrue(all(chunk.path == "notas-tematicas/05-principios-sociais.md" for chunk, _ in pairs))

        joined = "\n\n".join(chunk.text for chunk, _ in pairs)
        # Verify beginning (§ 160), middle (subsidiariedade § 186, solidariedade § 192), and end (§ 208)!
        self.assertIn("160", joined)
        self.assertIn("186", joined)
        self.assertIn("192", joined)
        self.assertIn("208", joined)
        self.assertIn("subsidiariedade", joined.lower())
        self.assertIn("solidariedade", joined.lower())
        self.assertIn("caridade", joined.lower())

    def test_exact_paragraph_lookup(self):
        self.assertEqual(extract_paragraph_numbers("Explique o § 186"), [186])
        self.assertEqual(extract_paragraph_numbers("O que dizem os parágrafos 160 a 163?"), [160, 161, 162, 163])

        repo = VectorIndexRepository()
        retriever = HybridRetriever(repo)
        pairs, mode = retriever.retrieve("O que ensina o § 186 do Compêndio?", top_k=6)
        self.assertIn("direto", mode)
        self.assertEqual(pairs[0][0].path, "notas-tematicas/05-principios-sociais.md")
        self.assertIn("186", pairs[0][0].text)
        self.assertIn("subsidiariedade", pairs[0][0].text.lower())

    def test_scoped_question_within_chapter_uses_focused_retrieval(self):
        self.assertFalse(
            is_full_document_intent("No capítulo 4, o que se afirma sobre a destinação universal dos bens?")
        )
        repo = VectorIndexRepository()
        retriever = HybridRetriever(repo)
        pairs, mode = retriever.retrieve(
            "No capítulo 4, o que se afirma sobre a destinação universal dos bens?",
            top_k=5,
        )
        self.assertIn("escopo (05-principios-sociais.md)", mode)
        self.assertEqual(pairs[0][0].path, "notas-tematicas/05-principios-sociais.md")


if __name__ == "__main__":
    unittest.main()
