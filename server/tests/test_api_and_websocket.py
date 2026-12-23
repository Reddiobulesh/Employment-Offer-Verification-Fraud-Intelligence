import time
import fitz
from fastapi.testclient import TestClient

from app.main import app


def _make_sample_pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (50, 60),
        "Synthetic Offer Letter\n"
        "Example Cloud Private Limited\n"
        "Candidate Name: Test Applicant\n"
        "Designation: QA Engineer\n"
        "Annual CTC: INR 8,00,000\n"
        "HR Email: careers@example.com\n"
        "Website: https://example.com\n",
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_health_and_upload_validation():
    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        # Reject invalid extension
        bad = client.post(
            "/api/upload",
            files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        )
        assert bad.status_code == 400

        # Reject spoofed PDF header
        spoof = client.post(
            "/api/upload",
            files={"file": ("fake.pdf", b"not-a-real-pdf", "application/pdf")},
        )
        assert spoof.status_code == 400


def test_full_upload_analyze_results_report_and_delete_flow():
    pdf_bytes = _make_sample_pdf_bytes()
    with TestClient(app) as client:
        up = client.post(
            "/api/upload",
            files={"file": ("offer_sample.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201
        scan_id = up.json()["scan_id"]

        # Test WebSocket connects cleanly
        with client.websocket_connect(f"/ws/scan/{scan_id}") as ws:
            ws.send_text("ping")
            pong = ws.receive_json()
            assert pong["type"] == "pong"

        an = client.post(f"/api/analyze/{scan_id}")
        assert an.status_code == 202

        # Wait up to 25 seconds for async pipeline completion
        status_val = "running"
        for _ in range(50):
            st = client.get(f"/api/scan/{scan_id}")
            assert st.status_code == 200
            status_val = st.json()["scan"]["status"]
            if status_val == "completed":
                break
            time.sleep(0.5)

        assert status_val == "completed"

        results = client.get(f"/api/scan/{scan_id}/results")
        assert results.status_code == 200
        body = results.json()
        assert body["summary"]["scan_id"] == scan_id
        assert len(body["verification_steps"]) == 17

        findings = client.get(f"/api/scan/{scan_id}/findings")
        assert findings.status_code == 200

        report = client.get(f"/api/scan/{scan_id}/report")
        assert report.status_code == 200
        assert report.headers["content-type"] == "application/pdf"
        assert "attachment;" in report.headers.get("content-disposition", "")
        assert report.content.startswith(b"%PDF-")

        inline_report = client.get(f"/api/scan/{scan_id}/report?inline=true")
        assert inline_report.status_code == 200
        assert inline_report.headers["content-type"] == "application/pdf"
        assert "inline;" in inline_report.headers.get("content-disposition", "")
        assert "frame-ancestors" in inline_report.headers.get("content-security-policy", "")
        assert inline_report.content.startswith(b"%PDF-")

        deleted = client.delete(f"/api/scan/{scan_id}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True
