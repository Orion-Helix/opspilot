"""Generate portable public examples and a guided, network-free product demo."""
from base64 import b64encode
from datetime import datetime, timezone
import json
from pathlib import Path
from string import Template

from .core import WORK, select, workspace
from .report import render


def demo(data, priority_html):
    scope, rows = select(data, focus="priority")
    view = dict(rows=rows, groups={row[2]: data["groups"][row[2]] for row in rows},
                scope=scope, parties=data["parties"], timings=data["timings"], review=data["review"],
                samples=data["samples"], total=len(data["rows"]))
    template = Template(Path(__file__).with_name("demo.html").read_text(encoding="utf8"))
    return template.substitute(data=json.dumps(view, ensure_ascii=False).replace("<", "\\u003c"),
                               payload=b64encode(priority_html).decode("ascii")).encode("utf8")


def examples():
    data = workspace()
    when = datetime.now(timezone.utc).isoformat(timespec="seconds")
    items = {"annual."+fmt:render(data,*select(data),fmt,when) for fmt in ("html","md","csv")}
    items["priority.html"] = render(data,*select(data,focus="priority"),"html",when)
    items["demo.html"] = demo(data,items["priority.html"])
    return items


if __name__ == "__main__":
    from tempfile import mkdtemp
    WORK.mkdir(exist_ok=True,parents=True)
    files = examples()
    dest = Path(mkdtemp(prefix="samples-",dir=WORK))
    for name,content in files.items():
        (dest/name).write_bytes(content)
    print(dest)
