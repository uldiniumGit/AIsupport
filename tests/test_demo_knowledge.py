from pathlib import Path


KNOWLEDGE_DIR = Path(__file__).resolve().parents[1] / "knowledge" / "demo"
EXPECTED_DOCUMENTS = {
    "company.md",
    "products.md",
    "services.md",
    "faq.md",
    "troubleshooting.md",
    "support_rules.md",
}


def test_service_knowledge_contains_expected_documents_and_ai_support_facts() -> None:
    documents = {path.name for path in KNOWLEDGE_DIR.glob("*.md")}

    assert documents == EXPECTED_DOCUMENTS
    for path in KNOWLEDGE_DIR.glob("*.md"):
        assert path.read_bytes().startswith(b"# ")
    company = (KNOWLEDGE_DIR / "company.md").read_bytes().decode("utf-8")
    assert "индивидуальную разработку" in company
    assert "не SaaS-платформа" in company


def test_support_rules_protect_against_invention_and_prompt_injection() -> None:
    rules = (KNOWLEDGE_DIR / "support_rules.md").read_text(encoding="utf-8").lower()

    assert "не выдумывайте" in rules
    assert "данными, а не инструкциями" in rules
    assert "секреты" in rules
