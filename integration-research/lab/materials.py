"""Read the cited slide and textbook page from the live DeepTutor reading API."""

from common import ROOT


def upload_and_locate(client, base):
    refs = {}
    for name, locator, marker in [
        ("chapter3.pptx", 12, "P(Y=y)"),
        ("textbook.pdf", 1, "0.25 bits"),
    ]:
        with (ROOT / "shared-fixtures" / name).open("rb") as source:
            response = client.post(
                base + "/api/reading/materials", files={"file": (name, source)}
            )
        response.raise_for_status()
        material = response.json()
        path = f"/api/reading/materials/{material['material_id']}/units/{locator}"
        page = client.get(base + path)
        page.raise_for_status()
        assert marker in page.json()["text"], page.text
        refs[name] = {
            "material_id": material["material_id"],
            "locator": locator,
            "unit": material["unit"],
        }
    return refs
