"""FIG 10.0 secure-tokens-path, paper-technical style.

Run: python3 -I scripts/diagrams/secure-tokens-path.py   (writes docs/cloud/images/secure-tokens-path-{light,dark}[-mobile].svg)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from core import Doc, THEMES

TITLE = "The path of a secret value and of its token"
DESC = ("A person types the value on the secure page, or your code sends it to the API. Browser Use Cloud makes a token "
        "and seals the value for the relay. Your code or the agent types only the token into the cloud browser. "
        "The token goes through the proxy to the relay. The relay swaps the token for the value, "
        "and only the site of the rules gets the value.")


def box(d, x, y, w, h, name, note, accent=False):
    t = d.t
    d.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{t["osoft"] if accent else t["fill"]}" '
          f'stroke="{t["orange"] if accent else t["ink2"]}" stroke-width="0.9"/>')
    d.text(x + w / 2, y + h / 2 - 3, name, 13, weight=600, anchor="middle")
    d.text(x + w / 2, y + h / 2 + 14, note, 11, fill=t["ink2"], anchor="middle")


def arrow(d, path, label, lx, ly, value=False, anchor="middle"):
    t = d.t
    color = t["orange"] if value else t["ink2"]
    d.add(f'<path d="{path}" stroke="{color}" stroke-width="1.2" marker-end="url(#{"av" if value else "at"})"/>')
    d.text(lx, ly, label, 11, fill=t["otext"] if value else t["ink2"], weight=600 if value else 400, mono=True, anchor=anchor)


def build(theme, mobile=False):
    t = THEMES[theme]
    d = Doc(360 if mobile else 720, 598 if mobile else 344, t, TITLE, DESC)
    d.paper("FIG 10.0", "SECURE TOKENS")
    for name, color in (("at", t["ink2"]), ("av", t["orange"])):
        d.defs.append(f'<marker id="{name}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
                      f'<path d="M1 1 L8 5 L1 9" stroke="{color}" stroke-width="1.2" fill="none"/></marker>')
    if mobile:
        x, w, h, step = 40, 220, 52, 88
        rows = [("Secure page or API", "gets the value"), ("Browser Use Cloud", "makes the token"),
                ("Cloud browser", "holds only the token"), ("Proxy", "sends rule hosts to the relay"),
                ("Relay", "swaps the token"), ("Site", "gets the value")]
        labels = ["value", "token", "token", "token", "value"]
        for i, (name, note) in enumerate(rows):
            y = 46 + i * step
            box(d, x, y, w, h, name, note, accent=i == 5)
            if i < 5:
                value = labels[i] == "value"
                arrow(d, f"M{x + w / 2} {y + h + 3} V{y + step - 5}", labels[i], x + w / 2 + 10, y + h + 22, value, anchor="start")
        y0, y1 = 46 + step + h / 2, 46 + 4 * step + h / 2
        d.add(f'<path d="M{x + w + 3} {y0} H{x + w + 26} V{y1} H{x + w + 6}" stroke="{t["orange"]}" stroke-width="1.2" '
              f'stroke-dasharray="4 3" marker-end="url(#av)"/>')
        d.text(x + w + 32, (y0 + y1) / 2 - 3, "sealed", 11, fill=t["otext"], weight=600, mono=True)
        d.text(x + w + 32, (y0 + y1) / 2 + 11, "value", 11, fill=t["otext"], weight=600, mono=True)
    else:
        box(d, 40, 44, 220, 52, "Secure page or API", "a person or your code sends the value")
        box(d, 40, 138, 484, 52, "Browser Use Cloud", "makes the token and seals the value for the relay")
        arrow(d, "M150 99 V131", "value", 162, 120, True, anchor="start")
        cols = [(40, "Cloud browser", "holds only the token"), (216, "Proxy", "routes rule hosts"),
                (392, "Relay", "swaps the token"), (568, "Site", "gets the value")]
        for i, (x, name, note) in enumerate(cols):
            box(d, x, 248, 132, 52, name, note, accent=i == 3)
            if i < 3:
                arrow(d, f"M{x + 135} 274 H{x + 170}", "value" if i == 2 else "token", x + 154, 266, i == 2)
        arrow(d, "M106 193 V241", "token", 118, 222, anchor="start")
        d.add(f'<path d="M458 193 V241" stroke="{t["orange"]}" stroke-width="1.2" stroke-dasharray="4 3" marker-end="url(#av)"/>')
        d.text(470, 222, "sealed value", 11, fill=t["otext"], weight=600, mono=True)
    return d


if __name__ == "__main__":
    for theme in ("light", "dark"):
        for mobile in (False, True):
            build(theme, mobile).save(f"secure-tokens-path-{theme}{'-mobile' if mobile else ''}")
