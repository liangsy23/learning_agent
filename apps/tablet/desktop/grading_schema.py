"""Typed results for marked homework and single-step rechecks."""
def record(fields):
    return {"type":"object", "properties":fields, "required":list(fields),
            "additionalProperties":False}

def format_for_grading():
    error=record({"region":{"type":"integer"},
                  "wrong":{"type":"string"},
                  "reason":{"type":"string"},
                  "correct":{"type":"string"},
                  "solution":{"type":"string"}})
    schema=record({"status":{"type":"string","enum":["mistakes","correct","uncertain"]},
                   "summary":{"type":"string"},
                   "mistakes":{"type":"array","items":error}})
    return {"type":"json_schema",
            "json_schema":{"name":"workbook_grade","strict":True,"schema":schema}}

def format_for_recheck():
    # Read the current crop before comparing it with any previous correction.
    schema=record({"observed":{"type":"string"},
                   "status":{"type":"string","enum":["correct","incorrect","uncertain"]},
                   "reason":{"type":"string"}})
    return {"type":"json_schema",
            "json_schema":{"name":"workbook_recheck","strict":True,"schema":schema}}
