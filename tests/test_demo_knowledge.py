from pathlib import Path


KNOWLEDGE_DIR = Path(__file__).resolve().parents[1] / "knowledge" / "demo"
EXPECTED_DOCUMENTS = {
    "company.md",
    "pricing.md",
    "business_scenarios.md",
    "consultation.md",
    "services.md",
    "faq.md",
}


def test_service_knowledge_contains_expected_documents_and_ai_support_facts() -> None:
    documents = {path.name for path in KNOWLEDGE_DIR.glob("*.md")}

    assert documents == EXPECTED_DOCUMENTS
    for path in KNOWLEDGE_DIR.glob("*.md"):
        assert path.read_bytes().startswith(b"# ")
