from pathlib import Path

from docket.tools.court_units import CourtUnits
from docket.tools.mcp_server import ToolServer
from docket.tools.registry import ToolRegistry

DOC_ID = "sc-012e230ed552c956"
ROOT = Path(__file__).resolve().parents[1]
ANNOTATIONS = (
    ROOT
    / "VAIDH_Agentic_AI_Assignment"
    / "VAIDH_Agentic_AI_Data_230"
    / "annotations"
)


def test_units_return_saved_fields_for_real_document():
    units = CourtUnits(ANNOTATIONS)
    result = units.metadata(DOC_ID)
    assert result["status"] == "ok"
    assert result["unit_id"] == "metadata"
    assert result["document_id"] == DOC_ID
    assert result["source_version"] == "clean_v1"
    assert result["source_text_sha256"]
    conclusions = units.conclusions(DOC_ID)
    assert conclusions["status"] == "ok"
    assert conclusions["document_id"] == DOC_ID


def test_missing_id_and_unavailable_unit_are_reported():
    units = CourtUnits(ANNOTATIONS)
    missing = units.ner("missing-document")
    assert missing["status"] == "missing"
    unknown = units.call("not-a-unit", DOC_ID)
    assert unknown["status"] == "unavailable"
    still = units.document_type(DOC_ID)
    assert still["status"] == "ok"


def test_mcp_wrapper_calls_same_registry():
    registry = ToolRegistry(available=["ping"])
    registry.register("ping", lambda args: {"status": "ok", "echo": args})
    server = ToolServer(registry)
    assert server.available()
    assert server.call("ping", {"n": 1})["echo"] == {"n": 1}
