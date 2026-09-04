#!/usr/bin/env python3
"""Can this model actually SEE an image?

Before any of the perception work can be believed on a node, one thing has to be
true there: an image handed to the model has to reach it. That is not a given —
the local node runs a vLLM server behind an Anthropic-compatible shim, and
whether the served model has a vision tower (and whether the shim forwards image
parts at all) is an open question that no amount of reading settles.

This asks the endpoint directly, with an image whose content is unambiguous.

    python3 tests/vision_probe.py --provider anthropic
    python3 tests/vision_probe.py --provider openai
    python3 tests/vision_probe.py --provider local --base-url http://127.0.0.1:8000/v1

Credentials come from the ask_gpt / ask_fable MCP server env in ~/.claude.json,
the same place tests/ask_review.py reads them. The local provider needs none.

Exit 0 means the model read the image. Any other exit means that node's
perception channel is the NUMERIC one, and a rendered chart is worth nothing
there — which is a finding, not a failure.
"""

import argparse
import base64
import io
import json
import os
import sys
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

# A shape with a single unambiguous answer, drawn rather than described, so a
# model that is merely guessing from the prompt cannot get it right.
SECRET_WORD = "SEVEN"
QUESTION = ("What word is written in this image? Reply with that word only, "
            "in capitals, and nothing else.")


def make_image():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        sys.exit("matplotlib is required to build the probe image "
                 "(it ships in the 'sandbox' extra)")
    fig, ax = plt.subplots(figsize=(4, 2), dpi=120)
    ax.text(0.5, 0.5, SECRET_WORD, ha="center", va="center", fontsize=64,
            fontweight="bold")
    ax.set_axis_off()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()


def load_keys():
    """API keys out of the Claude Code config, as tests/ask_review.py does."""
    path = os.path.expanduser("~/.claude.json")
    try:
        cfg = json.load(open(path))
    except (OSError, ValueError):
        return {}
    out = {}
    for name, provider in (("ask_gpt", "openai"), ("ask_fable", "anthropic")):
        env = (cfg.get("mcpServers", {}).get(name, {}) or {}).get("env", {}) or {}
        if env.get("ASK_API_KEY"):
            out[provider] = (env["ASK_API_KEY"], env.get("ASK_MODEL"))
    return out


def post(url, payload, headers, timeout=120):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def ask_anthropic(png, key, model):
    body = post("https://api.anthropic.com/v1/messages", {
        "model": model or "claude-fable-5",
        "max_tokens": 64,
        "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(png).decode()}},
            {"type": "text", "text": QUESTION}]}],
    }, {"x-api-key": key, "anthropic-version": "2023-06-01"})
    return "".join(b.get("text", "") for b in body.get("content", []))


def openai_style(content, key, model, base_url, local=False):
    """One OpenAI-shaped call.

    Two settings here are load-bearing on the LOCAL server and were both learned
    the hard way, by a first run that reported "the model cannot see images"
    when the model had not been given room to answer:

      * `enable_thinking: false` — the server runs with thinking ON by default,
        so the model spends its whole budget reasoning and returns `content:
        null` with `finish_reason: length`. That is indistinguishable from
        blindness unless you look at the finish reason.
      * a real `max_tokens` — 64 was not enough to get past the reasoning.
    """
    payload = {"model": model, "max_tokens": 512,
               "messages": [{"role": "user", "content": content}]}
    if local:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    body = post(f"{base_url.rstrip('/')}/chat/completions", payload,
                {"Authorization": f"Bearer {key or 'local'}"})
    choice = (body.get("choices") or [{}])[0]
    return (choice.get("message") or {}).get("content") or "", choice.get("finish_reason")


def ask_openai_style(png, key, model, base_url, local=False):
    data_uri = "data:image/png;base64," + base64.b64encode(png).decode()
    text, _ = openai_style([{"type": "image_url", "image_url": {"url": data_uri}},
                            {"type": "text", "text": QUESTION}],
                           key, model, base_url, local=local)
    return text


def control(key, model, base_url, local=False):
    """Text-only, same shape of question, BEFORE the image is sent.

    Without this a probe that is simply broken reports itself as a finding about
    the model's eyes. That happened on the first run here, and the conclusion it
    produced was wrong.
    """
    text, finish = openai_style(
        [{"type": "text", "text": f"Reply with the word {SECRET_WORD} in capitals, "
                                  f"nothing else."}],
        key, model, base_url, local=local)
    return SECRET_WORD in (text or "").upper(), text, finish


def local_model(base_url):
    """Whatever the local server is serving right now — the same models[0] the
    clyde shim picks."""
    with urllib.request.urlopen(f"{base_url.rstrip('/')}/models", timeout=10) as r:
        data = json.load(r).get("data") or []
    if not data:
        sys.exit(f"no models served at {base_url}")
    return data[0]["id"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--provider", choices=["anthropic", "openai", "local"],
                    default="anthropic")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1",
                    help="local provider only")
    ap.add_argument("--model", default=None)
    ap.add_argument("--save", default=None, help="write the probe image here")
    args = ap.parse_args()

    png = make_image()
    if args.save:
        with open(args.save, "wb") as fh:
            fh.write(png)
        print(f"probe image -> {args.save} ({len(png)} bytes)")

    try:
        if args.provider == "local":
            model = args.model or local_model(args.base_url)
            print(f"asking {model} at {args.base_url}")
            ok, text, finish = control(None, model, args.base_url, local=True)
            print(f"  text-only control: {text.strip()!r} (finish={finish})")
            if not ok:
                print("\nINCONCLUSIVE — the control failed, so this says nothing "
                      "about vision.\nThe model could not answer a TEXT question "
                      "either. Check max_tokens and\nwhether the server is running "
                      "with thinking enabled (finish_reason 'length'\nwith empty "
                      "content is the signature).")
                return 3
            answer = ask_openai_style(png, None, model, args.base_url, local=True)
        else:
            keys = load_keys()
            if args.provider not in keys:
                sys.exit(f"no {args.provider} key in ~/.claude.json "
                         f"(looked at ask_gpt / ask_fable env)")
            key, cfg_model = keys[args.provider]
            model = args.model or cfg_model
            print(f"asking {model or '(provider default)'} via {args.provider}")
            if args.provider == "anthropic":
                answer = ask_anthropic(png, key, model)
            else:
                answer = ask_openai_style(png, key, model or "gpt-4o",
                                          "https://api.openai.com/v1")
    except Exception as exc:
        print(f"\nFAIL — the request itself failed: {type(exc).__name__}: {exc}")
        print("If this is the local endpoint, the served model may have no vision\n"
              "tower, or the server may reject image parts outright. Either way\n"
              "that node's perception channel is the NUMERIC one.")
        return 2

    text = (answer or "").strip()
    print(f"\nanswered: {text!r}")
    if SECRET_WORD in text.upper():
        print("\nPASS — the model read the image. A rendered chart is worth "
              "something on this node.")
        return 0
    print(f"\nFAIL — expected {SECRET_WORD!r}. The model did not read the image, "
          "so a rendered\nchart is worth nothing here and the numeric path "
          "(measure/fit_line) is this\nnode's only perception channel. That is a "
          "finding to record, not a bug to fix.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
