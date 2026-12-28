"""Opt-in, first two calls of an emulator test. Save counters only, no raw responses."""
from pathlib import Path
import json
import re

class TestMeter:
    def __init__(self,folder):
        self.count=0
        self.file=folder/"math-usage.jsonl"
    def record(self,status,reply,n_images):
        if self.count>=2: return
        self.count+=1
        stats={"call":self.count,"http":int(status),"images":n_images}
        if not isinstance(reply,dict): reply={}
        if status==200:
            model=reply.get("model")
            if isinstance(model,str) and re.fullmatch(r"gpt-6-luna(?:-\d{4}-\d{2}-\d{2})?",model):
                stats["model"]=model
            tier=reply.get("service_tier")
            if tier in ("auto","default","flex","scale","priority","standard","fast"): stats["tier"]=tier
            usage=reply.get("usage") or {}
            for name in ("prompt_tokens","completion_tokens","total_tokens"):
                if type(usage.get(name)) is int: stats[name]=usage[name]
            for group in ("prompt_tokens_details","completion_tokens_details"):
                for k,v in (usage.get(group) or {}).items():
                    if k in {"cached_tokens","cache_creation_tokens","cache_write_tokens",
                             "cache_creation_input_tokens","reasoning_tokens","image_tokens","text_tokens"} and type(v) is int:
                        stats[group+"."+k]=v
        else:
            err=reply.get("error") or {}
            for k in ("code","type","param"):
                token=err.get(k)
                if token in ("invalid_api_key","insufficient_quota","rate_limit_exceeded","model_not_found",
                             "invalid_request_error","unsupported_parameter","unsupported_value","invalid_value",
                             "unsupported_country_region_territory","permission_denied","invalid_model",
                             "organization_deactivated","account_deactivated","billing_hard_limit_reached",
                             "model","reasoning_effort","max_completion_tokens","store","messages","invalid_image"):
                    stats[k]=token
        with self.file.open("a",encoding="ascii") as dest:
            dest.write(json.dumps(stats,ensure_ascii=True)+"\n")
