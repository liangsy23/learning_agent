"""S03: measure the first correct, visible step on the ordinary streaming chat route."""
import argparse
import json
import re
from time import monotonic
from uuid import uuid4

import pymupdf
from journey_client import api, conversation, output_directory, save, session


def main():
    args = argparse.ArgumentParser()
    args.add_argument("run_id")
    out = output_directory(args.parse_args().run_id)
    source = out / "classroom-blackboard.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=540,height=350)
        lines = ["Series RC circuit, no load", "The capacitor voltage is v(t); the source voltage is E(t).",
                 "Line 1: i(t) = C dv(t)/dt", "Line 2: i(t) = [E(t) - v(t)] / R",
                 "Line 3: RC dv(t)/dt + v(t) = E(t)"]
        for i,line in enumerate(lines):
            page.insert_text((35,42 + 43*i),line,fontsize=14)
        doc.save(source)
    with session() as client:
        asset = api(client,"POST","files",params={"name":source.name},content=source.read_bytes())["id"]
        page = api(client,"GET","workspace/materials/"+asset,params={"page":1})
        assert "Line 3:" in page["text"] and "Line 2:" in page["text"]
        cid = conversation(client,out,"讲台上的第三行")
        run_id = str(uuid4())
        question = "我刚才走神了，老师的板书从第二行是怎么得到第三行的？用两句话补上中间跳过的那一步。"
        started = monotonic()
        api(client,"POST",f"agent/conversations/{cid}/turns",json={"id":run_id,"engine":"qwenpaw",
            "capability":"chat","text":question,"source":{"asset_id":asset,"page":1}})
        times = {"ack_s":round(monotonic()-started,3)}
        answers=[]
        with client.stream("GET",f"/api/agent/runs/{run_id}/events",params={"follow":True},timeout=150) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                event = json.loads(line)
                if event["event"]=="answer":
                    text=event["data"].get("text","")
                    if text:
                        t=round(monotonic()-started,3)
                        times.setdefault("first_text_s",t)
                        answers.append({"t":t,"text":text})
                if event["event"]=="snapshot" and event["data"]["state"]=="completed":
                    times["complete_s"]=round(monotonic()-started,3)
                    break
        save(out/"frames.json",answers)
        assert answers
        save(out/"measurement.json",{"asset":asset,"conversation":cid,"run":run_id,
            "verified_page_text":page["text"],**times,"answer":answers[-1]["text"]})
        print(out,times,answers[-1]["text"])


if __name__ == "__main__":
    main()
